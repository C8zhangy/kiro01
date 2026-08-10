"""测试 2.4-kind-periodic：户类识别、周期分析、去重键构建。"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

# 确保 src 在路径中
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pytest

from feature.subject_kind_detector import SubjectKind, detect_subject_kind, extract_subject_name
from feature.periodic_analyzer import PeriodicResult, analyze_periodic
from dedup.dedup_key_builder import build_dedup_key, canonicalize_field


# ── subject_kind_detector ──────────────────────────────────────────────────

class TestDetectSubjectKind:
    def test_personal_2char(self):
        assert detect_subject_kind("张三") == SubjectKind.PERSONAL

    def test_personal_3char(self):
        assert detect_subject_kind("李小明") == SubjectKind.PERSONAL

    def test_personal_4char(self):
        assert detect_subject_kind("欧阳修文") == SubjectKind.PERSONAL

    def test_personal_1char_unknown(self):
        assert detect_subject_kind("张") == SubjectKind.UNKNOWN

    def test_personal_5char_unknown(self):
        assert detect_subject_kind("张三李四五") == SubjectKind.UNKNOWN

    def test_corporate_youxian(self):
        assert detect_subject_kind("XX有限公司") == SubjectKind.CORPORATE

    def test_corporate_jituan(self):
        assert detect_subject_kind("深圳市XX集团") == SubjectKind.CORPORATE

    @pytest.mark.parametrize("kw", [
        "公司", "有限", "集团", "企业", "工厂", "商行",
        "合伙", "事务所", "协会", "基金", "中心", "学校", "医院",
    ])
    def test_corporate_keywords(self, kw):
        assert detect_subject_kind(f"某{kw}") == SubjectKind.CORPORATE

    def test_none_unknown(self):
        assert detect_subject_kind(None) == SubjectKind.UNKNOWN

    def test_empty_unknown(self):
        assert detect_subject_kind("") == SubjectKind.UNKNOWN


class TestExtractSubjectName:
    def test_name_cell_priority(self):
        assert extract_subject_name("李四", "张三_工商银行.xlsx") == "李四"

    def test_filename_fallback(self):
        assert extract_subject_name(None, "张三_工商银行.xlsx") == "张三"

    def test_filename_no_underscore(self):
        assert extract_subject_name(None, "report.xlsx") is None

    def test_filename_no_chinese(self):
        assert extract_subject_name(None, "abc_def.xlsx") is None

    def test_both_none(self):
        assert extract_subject_name(None, None) is None

    def test_name_cell_empty_uses_filename(self):
        assert extract_subject_name("  ", "王五_建设银行.xlsx") == "王五"

    def test_filename_with_path(self):
        assert extract_subject_name(None, r"C:\data\赵六_招商银行.xlsx") == "赵六"


# ── periodic_analyzer ─────────────────────────────────────────────────────

def _make_conn() -> sqlite3.Connection:
    """创建内存数据库并建表。"""
    conn = sqlite3.connect(":memory:")
    conn.execute("""
        CREATE TABLE import_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id TEXT NOT NULL UNIQUE,
            source_file TEXT NOT NULL,
            task_type TEXT,
            sample_count INTEGER DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            import_batch_id INTEGER NOT NULL,
            source_file TEXT NOT NULL,
            row_index INTEGER NOT NULL,
            counterparty_hash TEXT,
            timestamp_raw TEXT,
            net_amount REAL,
            dedup_key TEXT NOT NULL DEFAULT '',
            subject_kind TEXT NOT NULL DEFAULT 'personal',
            freetext_concat TEXT NOT NULL DEFAULT ''
        )
    """)
    conn.execute("""
        CREATE TABLE periodic_cache (
            account_no TEXT NOT NULL,
            counterparty_hash TEXT NOT NULL,
            last_ts TEXT NOT NULL,
            count_90d INTEGER NOT NULL DEFAULT 1,
            amount_cv_90d REAL,
            day_of_month_mode INTEGER,
            interval_days_median REAL,
            is_periodic INTEGER DEFAULT 0,
            PRIMARY KEY (account_no, counterparty_hash)
        )
    """)
    conn.commit()
    return conn


def _insert_batch(conn: sqlite3.Connection, batch_id: str) -> int:
    cur = conn.execute(
        "INSERT INTO import_batches (batch_id, source_file) VALUES (?, ?)",
        (batch_id, batch_id),
    )
    conn.commit()
    return cur.lastrowid


def _insert_sample(conn, batch_id_row, cp_hash, ts, amount):
    conn.execute(
        "INSERT INTO samples (import_batch_id, source_file, row_index, counterparty_hash, timestamp_raw, net_amount) VALUES (?,?,?,?,?,?)",
        (batch_id_row, "f", 0, cp_hash, ts, amount),
    )
    conn.commit()


class TestAnalyzePeriodic:
    def test_empty_file_returns_empty(self):
        conn = _make_conn()
        _insert_batch(conn, "empty_file")
        result = analyze_periodic(conn, "empty_file")
        assert result == []

    def test_single_record_not_periodic(self):
        conn = _make_conn()
        bid = _insert_batch(conn, "single")
        _insert_sample(conn, bid, "aabbccdd", "2024-01-15", 100.0)
        results = analyze_periodic(conn, "single")
        assert len(results) == 1
        r = results[0]
        assert r.same_pair_count_90d == 1
        assert r.is_periodic is False

    def test_periodic_28_33_days(self):
        conn = _make_conn()
        bid = _insert_batch(conn, "periodic")
        dates = ["2024-01-01", "2024-01-30", "2024-02-28", "2024-03-28"]
        for d in dates:
            _insert_sample(conn, bid, "hash001", d, 500.0)
        results = analyze_periodic(conn, "periodic")
        r = next(x for x in results if x.counterparty_hash == "hash001")
        assert r.is_periodic is True
        assert r.same_pair_count_90d == 4

    def test_irregular_intervals_not_periodic(self):
        conn = _make_conn()
        bid = _insert_batch(conn, "irregular")
        dates = ["2024-01-01", "2024-01-06", "2024-03-07", "2024-03-19"]
        for d in dates:
            _insert_sample(conn, bid, "hash002", d, 500.0)
        results = analyze_periodic(conn, "irregular")
        r = next(x for x in results if x.counterparty_hash == "hash002")
        assert r.is_periodic is False

    def test_high_cv_not_periodic(self):
        """CV 极高（金额差异大）即使间隔规律也不是周期。"""
        conn = _make_conn()
        bid = _insert_batch(conn, "highcv")
        dates = ["2024-01-01", "2024-01-30", "2024-02-28"]
        amounts = [1.0, 10000.0, 0.01]
        for d, a in zip(dates, amounts):
            _insert_sample(conn, bid, "hash003", d, a)
        results = analyze_periodic(conn, "highcv")
        r = next(x for x in results if x.counterparty_hash == "hash003")
        assert r.is_periodic is False

    def test_cache_count_equals_unique_hashes(self):
        conn = _make_conn()
        bid = _insert_batch(conn, "multi")
        for cp in ["h1", "h2", "h3"]:
            for d in ["2024-01-01", "2024-01-30", "2024-02-28"]:
                _insert_sample(conn, bid, cp, d, 100.0)
        results = analyze_periodic(conn, "multi")
        assert len(results) == 3
        cached = conn.execute("SELECT COUNT(*) FROM periodic_cache").fetchone()[0]
        assert cached == 3


# ── dedup_key_builder ─────────────────────────────────────────────────────

class TestCanonicalizeField:
    def test_amount_removes_comma(self):
        assert canonicalize_field("1,234.56", "amount") == canonicalize_field("1234.56", "amount")

    def test_amount_bracket_negative(self):
        assert canonicalize_field("(500)", "amount") == canonicalize_field("-500", "amount")

    def test_date_slash_to_dash(self):
        assert canonicalize_field("2024/1/5", "date") == "2024-01-05"

    def test_date_already_normalized(self):
        assert canonicalize_field("2024-01-05", "date") == "2024-01-05"

    def test_none_returns_empty(self):
        assert canonicalize_field(None, "remark") == "<EMPTY>"

    def test_empty_string_returns_empty(self):
        assert canonicalize_field("", "remark") == "<EMPTY>"


class TestBuildDedupKey:
    def test_same_transaction_different_format(self):
        fields_a = {
            "date": "2024/1/5",
            "amount": "1,234.56",
            "counterparty_name": "张三",
            "counterparty_account": "6222001234",
            "bank_serial_no": "SN001",
            "transaction_type": "转账",
            "balance": "10,000.00",
            "remark": "工资",
        }
        fields_b = {
            "date": "2024-01-05",
            "amount": "1234.56",
            "counterparty_name": "张三",
            "counterparty_account": "6222001234",
            "bank_serial_no": "SN001",
            "transaction_type": "转账",
            "balance": "10000.00",
            "remark": "工资",
        }
        assert build_dedup_key(fields_a) == build_dedup_key(fields_b)

    def test_all_none_fields(self):
        fields = {k: None for k in ["date", "amount", "counterparty_name",
                                     "counterparty_account", "bank_serial_no",
                                     "transaction_type", "balance", "remark"]}
        key = build_dedup_key(fields)
        assert isinstance(key, str) and len(key) == 64

    def test_different_transactions_different_key(self):
        f1 = {"date": "2024-01-01", "amount": "100", "counterparty_name": "A",
              "counterparty_account": "1", "bank_serial_no": "X",
              "transaction_type": "T", "balance": "0", "remark": ""}
        f2 = dict(f1)
        f2["amount"] = "200"
        assert build_dedup_key(f1) != build_dedup_key(f2)

    def test_field_order_irrelevant(self):
        """字段顺序变化不影响 hash（按固定 key 排序）。"""
        base = {"date": "2024-01-01", "amount": "100", "counterparty_name": "B",
                "counterparty_account": "2", "bank_serial_no": "Y",
                "transaction_type": "U", "balance": "50", "remark": "test"}
        # Python dict 顺序不影响结果，因为 build_dedup_key 按 _FIELD_ORDER 取值
        reordered = {k: base[k] for k in reversed(list(base.keys()))}
        assert build_dedup_key(base) == build_dedup_key(reordered)

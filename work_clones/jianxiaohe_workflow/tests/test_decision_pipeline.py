"""tests/test_decision_pipeline.py — 6.1-pipeline 验收测试"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# 确保 src 在路径中
_SRC = Path(__file__).parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from src.bootstrap.sqlite_schema import init_database
from src.decision.decision_pipeline import (
    ClassifySummary,
    RowDecision,
    _is_cold_start,
    run_classify_pipeline,
    run_intake_pipeline,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mem_conn():
    """内存 SQLite，含完整 schema。"""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    # 建表（复用 schema statements）
    from src.bootstrap.sqlite_schema import SCHEMA_STATEMENTS
    for stmt in SCHEMA_STATEMENTS:
        conn.execute(stmt)
    conn.commit()
    yield conn
    conn.close()


_COL_MAP: dict = {
    "counterparty_name": "cp_name",
    "counterparty_account": "cp_account",
    "amount": "amount",
    "date": "date",
    "income": "income",
    "expense": "expense",
    "balance": "balance",
    "bank_serial_no": "serial",
    "label_type": "label_type",
    "label_info": "label_info",
}

_SUBJECT_KIND = "personal"
_ACCOUNT_NO = "6225880123456789"


def _make_rows(n: int, freetext: str = "工资 发放") -> list[dict]:
    return [
        {
            "cp_name": "某公司",
            "cp_account": "1234567890",
            "amount": "5000",
            "date": "2024-01-15",
            "income": "5000",
            "expense": "",
            "balance": "10000",
            "serial": f"SN{i:06d}",
            "label_type": "工资",
            "label_info": "某公司工资",
            "freetext": freetext,
        }
        for i in range(n)
    ]


# ---------------------------------------------------------------------------
# 冷启动测试
# ---------------------------------------------------------------------------

class TestColdStart:
    def test_cold_start_all_blank(self, mem_conn):
        """0 样本时全部 is_blank=True，confidence=0。"""
        rows = _make_rows(5)
        gen = run_classify_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "1"
        )
        decisions = list(gen)
        assert len(decisions) == 5
        for d in decisions:
            assert d.is_blank is True
            assert d.confidence == 0

    def test_cold_start_no_source_modification(self, mem_conn):
        """冷启动后 samples 表仍为空（未写入任何样本）。"""
        rows = _make_rows(3)
        gen = run_classify_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "1"
        )
        list(gen)
        count = mem_conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        assert count == 0


# ---------------------------------------------------------------------------
# 空 freetext 行
# ---------------------------------------------------------------------------

class TestEmptyFreetext:
    def test_empty_freetext_no_retriever_call(self, mem_conn):
        """空 freetext 行直接留空，不触发任何 retriever.query。"""
        bm25 = MagicMock()
        entity = MagicMock()
        periodic = MagicMock()

        rows = [{"cp_name": "", "cp_account": "", "amount": "", "date": "",
                 "income": "", "expense": "", "balance": "", "serial": "",
                 "label_type": "", "label_info": "", "freetext": ""}]
        gen = run_classify_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "1",
            bm25_retriever=bm25, entity_retriever=entity, periodic_retriever=periodic,
        )
        decisions = list(gen)
        assert decisions[0].is_blank is True
        bm25.query.assert_not_called()
        entity.query.assert_not_called()
        periodic.query.assert_not_called()


# ---------------------------------------------------------------------------
# freetext 缓存
# ---------------------------------------------------------------------------

class TestFreetextCache:
    def test_cache_hit_reduces_retriever_calls(self, mem_conn):
        """50 行相同 freetext → retriever.query 仅调用一次。"""
        # 先插入一条样本使非冷启动
        _insert_sample(mem_conn, "工资 发放", "工资", "某公司工资")

        bm25 = MagicMock()
        bm25.query.return_value = []
        entity = MagicMock()
        entity.query.return_value = []
        periodic = MagicMock()
        periodic.query.return_value = []

        # 50 行完全相同的交易字段（serial 相同），freetext_concat 相同
        same_rows = [
            {"cp_name": "某公司", "cp_account": "1234567890", "amount": "5000",
             "date": "2024-01-15", "income": "5000", "expense": "", "balance": "10000",
             "serial": "SN000000", "label_type": "工资", "label_info": "某公司工资",
             "freetext": "工资 发放"}
            for _ in range(50)
        ]
        gen = run_classify_pipeline(
            mem_conn, same_rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "1",
            bm25_retriever=bm25, entity_retriever=entity, periodic_retriever=periodic,
        )
        list(gen)
        # 同 freetext 只查一次
        assert bm25.query.call_count == 1


# ---------------------------------------------------------------------------
# 闭环测试：入库后能命中
# ---------------------------------------------------------------------------

class TestIntakeAndClassify:
    def test_intake_then_classify_hits(self, mem_conn):
        """入库样本后，相同文本打标能命中，confidence > 0，label 非空。"""
        # 入库 10 条相同标签样本
        rows = _make_rows(10, freetext="工资 发放")
        result = run_intake_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "intake-1",
            "test_file.xlsx",
        )
        assert result.inserted > 0

        # 查出已入库的 sample_id，用于 mock bm25 返回
        sample_ids = [
            r[0] for r in mem_conn.execute(
                "SELECT id FROM samples ORDER BY id LIMIT 7"
            ).fetchall()
        ]

        # mock bm25 返回已入库样本，使 vote_topk 有足够候选
        bm25 = MagicMock()
        bm25_hit = MagicMock()
        bm25_hit.bm25_score = 0.9
        bm25_hits = []
        for sid in sample_ids:
            h = MagicMock()
            h.sample_id = sid
            h.bm25_score = 0.9
            bm25_hits.append(h)
        bm25.query.return_value = bm25_hits

        # 分类同文本
        classify_rows = _make_rows(1, freetext="工资 发放")
        gen = run_classify_pipeline(
            mem_conn, classify_rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "2",
            bm25_retriever=bm25,
        )
        decisions = list(gen)
        assert len(decisions) == 1
        assert decisions[0].confidence > 0
        assert decisions[0].label != ""


# ---------------------------------------------------------------------------
# Generator yield 逐行
# ---------------------------------------------------------------------------

class TestGeneratorYield:
    def test_generator_yields_row_by_row(self, mem_conn):
        """Generator 逐行 yield，不攒内存。"""
        rows = _make_rows(10)
        gen = run_classify_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "1"
        )
        count = 0
        for d in gen:
            assert isinstance(d, RowDecision)
            count += 1
        assert count == 10


# ---------------------------------------------------------------------------
# decision_log 写入
# ---------------------------------------------------------------------------

class TestDecisionLog:
    def test_decision_log_count_equals_rows(self, mem_conn):
        """decision_log 行数 == 总数据行数。"""
        # 先创建 task_history 记录
        th_id = mem_conn.execute(
            "INSERT INTO task_history (source_file, task_type, start_time)"
            " VALUES ('f', 'classify', '2024-01-01 00:00:00')"
        ).lastrowid
        mem_conn.commit()

        rows = _make_rows(7)
        gen = run_classify_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, str(th_id)
        )
        list(gen)
        mem_conn.commit()

        count = mem_conn.execute(
            "SELECT COUNT(*) FROM decision_log WHERE task_history_id=?", (th_id,)
        ).fetchone()[0]
        assert count == 7


# ---------------------------------------------------------------------------
# intake 去重
# ---------------------------------------------------------------------------

class TestIntakeDeduplicate:
    def test_duplicate_rows_no_double_insert(self, mem_conn):
        """重复样本走 revision 覆盖，samples 表无重复。"""
        rows = _make_rows(5)
        run_intake_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "t1", "f.xlsx"
        )
        # 再次入库相同行
        run_intake_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "t2", "f.xlsx"
        )
        # dedup_key 唯一约束保证无重复
        count = mem_conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        # 5 行唯一 dedup_key（相同行 dedup_key 相同，覆盖后仍 5 条）
        assert count == 5

    def test_revision_log_on_overwrite(self, mem_conn):
        """覆盖时 sample_revision_log 有记录。"""
        rows = _make_rows(3)
        run_intake_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "t1", "f.xlsx"
        )
        # 修改 label 再次入库（触发 overwrite）
        rows2 = [dict(r, label_type="其他", label_info="其他收入") for r in rows]
        run_intake_pipeline(
            mem_conn, rows2, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "t2", "f.xlsx"
        )
        rev_count = mem_conn.execute(
            "SELECT COUNT(*) FROM sample_revision_log"
        ).fetchone()[0]
        assert rev_count >= 1


# ---------------------------------------------------------------------------
# 总结日志
# ---------------------------------------------------------------------------

class TestSummaryLog:
    def test_summary_fields(self, mem_conn):
        """总结包含 total_rows/labeled_count/blank_count/置信度分布/标签分布。"""
        rows = _make_rows(4)
        gen = run_classify_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "1"
        )
        # 消费 generator 并获取 return value
        decisions = []
        try:
            while True:
                decisions.append(next(gen))
        except StopIteration as e:
            summary = e.value

        assert isinstance(summary, ClassifySummary)
        assert summary.total_rows == 4
        assert summary.labeled_count + summary.blank_count == 4
        assert set(summary.confidence_distribution.keys()) == {"high", "medium", "low"}
        assert isinstance(summary.label_distribution, dict)


# ---------------------------------------------------------------------------
# task_history intake 路径
# ---------------------------------------------------------------------------

class TestIntakeTaskHistory:
    def test_intake_creates_task_history(self, mem_conn):
        """run_intake_pipeline 应创建 task_history 记录（create + finish）。"""
        rows = _make_rows(3)
        run_intake_pipeline(
            mem_conn, rows, _COL_MAP, _SUBJECT_KIND, _ACCOUNT_NO, "t1", "f.xlsx"
        )
        mem_conn.commit()
        row = mem_conn.execute(
            "SELECT task_type, status, total_rows FROM task_history WHERE task_type='intake'"
        ).fetchone()
        assert row is not None, "task_history 中应有 intake 记录"
        assert row[1] == "SUCCESS"
        assert row[2] == 3


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------

def _insert_sample(conn: sqlite3.Connection, freetext: str, label_type: str, label_info: str) -> int:
    """直接插入一条样本（测试辅助）。"""
    # 先创建 import_batches 记录
    cur = conn.execute(
        "INSERT INTO import_batches (batch_id, source_file, task_type) VALUES (?, ?, ?)",
        ("test_batch_001", "test.xlsx", "intake"),
    )
    batch_id = cur.lastrowid
    cur2 = conn.execute(
        "INSERT INTO samples (import_batch_id, source_file, row_index, subject_kind,"
        " dedup_key, freetext_concat, label_type, label_info, label_source)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (batch_id, "test.xlsx", 0, "personal",
         f"dk_{freetext[:8]}", freetext, label_type, label_info, "human"),
    )
    conn.commit()
    return cur2.lastrowid

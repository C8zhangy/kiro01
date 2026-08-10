"""特征工程模块测试（任务卡 2.3-feature）。"""
from __future__ import annotations

import math
import sqlite3
import sys
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from feature.cell_type_probe import CellType, probe_cell_type
from feature.freetext_builder import build_freetext_concat
from feature.entity_extractor import EntityExtractor
from feature.counterparty_hash import compute_counterparty_hash
from feature.amount_bucket import bucket_amount
from feature.feature_row import FeatureRow


# ─── probe_cell_type ───────────────────────────────────────────────────────────

class TestProbeCellType:
    def test_empty_none(self):
        assert probe_cell_type(None) == CellType.EMPTY

    def test_empty_str(self):
        assert probe_cell_type("") == CellType.EMPTY

    def test_empty_whitespace(self):
        assert probe_cell_type("   ") == CellType.EMPTY

    def test_amount_plain(self):
        assert probe_cell_type("1234.56") == CellType.AMOUNT

    def test_amount_thousands(self):
        assert probe_cell_type("1,234.56") == CellType.AMOUNT

    def test_amount_negative(self):
        assert probe_cell_type("-500.00") == CellType.AMOUNT

    def test_date_dash(self):
        assert probe_cell_type("2024-01-01") == CellType.DATE

    def test_date_slash(self):
        assert probe_cell_type("2024/1/1") == CellType.DATE

    def test_date_compact(self):
        assert probe_cell_type("20240101") == CellType.DATE

    def test_card_no_19digits(self):
        assert probe_cell_type("6228480402564890018") == CellType.CARD_NO

    def test_card_no_19digits_2(self):
        assert probe_cell_type("6222021302026148000") == CellType.CARD_NO

    def test_card_no_19digits_3(self):
        assert probe_cell_type("9558820200012345678") == CellType.CARD_NO

    def test_account_no_with_dash(self):
        assert probe_cell_type("6228-4804-0256-489") == CellType.ACCOUNT_NO

    def test_account_no_plain(self):
        assert probe_cell_type("62284804025648900") == CellType.ACCOUNT_NO

    def test_account_no_plain_10digits(self):
        assert probe_cell_type("1234567890") == CellType.ACCOUNT_NO

    def test_serial_no(self):
        assert probe_cell_type("TXN20240101A") == CellType.SERIAL_NO

    def test_serial_no_2(self):
        assert probe_cell_type("PAY2024ABC123") == CellType.SERIAL_NO

    def test_serial_no_3(self):
        assert probe_cell_type("ABCD12345678") == CellType.SERIAL_NO

    def test_name_org_company(self):
        assert probe_cell_type("阿里巴巴有限公司") == CellType.NAME_ORG

    def test_name_org_group(self):
        assert probe_cell_type("华为集团") == CellType.NAME_ORG

    def test_name_org_bank(self):
        assert probe_cell_type("中国银行") == CellType.NAME_ORG

    def test_name_person_2chars(self):
        assert probe_cell_type("张三") == CellType.NAME_PERSON

    def test_name_person_3chars(self):
        assert probe_cell_type("李小明") == CellType.NAME_PERSON

    def test_name_person_4chars(self):
        assert probe_cell_type("欧阳修文") == CellType.NAME_PERSON

    def test_freetext(self):
        assert probe_cell_type("转账备注说明") == CellType.FREETEXT

    def test_freetext_2(self):
        assert probe_cell_type("代发工资款项") == CellType.FREETEXT

    def test_freetext_3(self):
        assert probe_cell_type("购买商品退款") == CellType.FREETEXT

    def test_sequence_small_number(self):
        assert probe_cell_type("1") == CellType.SEQUENCE

    def test_sequence_multi(self):
        assert probe_cell_type("999") == CellType.SEQUENCE

    def test_sequence_6digits(self):
        assert probe_cell_type("123456") == CellType.SEQUENCE


# ─── build_freetext_concat ─────────────────────────────────────────────────────

class TestFreetextBuilder:
    def test_skip_sequence_and_empty(self):
        values = [100.0, "转账备注", 1, None]
        types = [CellType.AMOUNT, CellType.FREETEXT, CellType.SEQUENCE, CellType.EMPTY]
        result = build_freetext_concat(values, types)
        assert result == "100.0 转账备注"

    def test_no_leading_trailing_spaces(self):
        values = ["  备注  ", "说明"]
        types = [CellType.FREETEXT, CellType.FREETEXT]
        result = build_freetext_concat(values, types)
        assert result == result.strip()

    def test_all_skip(self):
        values = [1, None]
        types = [CellType.SEQUENCE, CellType.EMPTY]
        assert build_freetext_concat(values, types) == ""

    def test_mixed_types_only_freetext(self):
        values = ["1,234.56", "张三", "转账给朋友", 5, ""]
        types = [CellType.AMOUNT, CellType.NAME_PERSON, CellType.FREETEXT, CellType.SEQUENCE, CellType.EMPTY]
        result = build_freetext_concat(values, types)
        assert "转账给朋友" in result
        assert "1,234.56" in result
        assert "张三" in result


# ─── EntityExtractor ───────────────────────────────────────────────────────────

def _make_conn_with_samples(rows: list[tuple[str, str]]) -> sqlite3.Connection:
    """创建内存数据库并插入测试样本。"""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE samples (id INTEGER PRIMARY KEY, label_type TEXT, label_info TEXT)"
    )
    conn.executemany(
        "INSERT INTO samples (label_type, label_info) VALUES (?, ?)", rows
    )
    conn.commit()
    return conn


class TestEntityExtractor:
    def test_empty_dict_no_error(self):
        conn = _make_conn_with_samples([])
        extractor = EntityExtractor(conn)
        assert extractor.extract("任意文本") == []

    def test_extract_single_hit(self):
        conn = _make_conn_with_samples([("person", "张三")])
        extractor = EntityExtractor(conn)
        result = extractor.extract("付给张三的款项")
        assert "张三" in result

    def test_extract_multiple_hits(self):
        conn = _make_conn_with_samples([("person", "张三"), ("person", "李四")])
        extractor = EntityExtractor(conn)
        result = extractor.extract("付给张三和李四")
        assert "张三" in result
        assert "李四" in result

    def test_rebuild(self):
        conn = _make_conn_with_samples([])
        extractor = EntityExtractor(conn)
        assert extractor.extract("张三") == []
        conn.execute("INSERT INTO samples (label_type, label_info) VALUES ('person', '张三')")
        conn.commit()
        extractor.rebuild(conn)
        assert "张三" in extractor.extract("付给张三")

    def test_no_match(self):
        conn = _make_conn_with_samples([("person", "张三")])
        extractor = EntityExtractor(conn)
        assert extractor.extract("王五转账") == []


# ─── compute_counterparty_hash ─────────────────────────────────────────────────

class TestCounterpartyHash:
    def test_all_none_returns_empty(self):
        assert compute_counterparty_hash(None, None, None) == ""

    def test_deterministic(self):
        h1 = compute_counterparty_hash("6228xxxx", None, "张三")
        h2 = compute_counterparty_hash("6228xxxx", None, "张三")
        assert h1 == h2

    def test_length_16(self):
        h = compute_counterparty_hash("6228xxxx", None, "张三")
        assert len(h) == 16

    def test_different_inputs_different_hash(self):
        h1 = compute_counterparty_hash("6228xxxx", None, "张三")
        h2 = compute_counterparty_hash("6228xxxx", None, "李四")
        assert h1 != h2

    def test_partial_none(self):
        h = compute_counterparty_hash(None, "6228000000000000000", None)
        assert len(h) == 16


# ─── bucket_amount ─────────────────────────────────────────────────────────────

class TestBucketAmount:
    def test_zero(self):
        bid, log_val = bucket_amount(0.0)
        assert bid == 0
        assert log_val == 0.0

    def test_bucket0_low(self):
        bid, _ = bucket_amount(0.01)
        assert bid == 0

    def test_bucket0_upper_boundary(self):
        bid, _ = bucket_amount(99.99)
        assert bid == 0

    def test_bucket1_at_100(self):
        bid, _ = bucket_amount(100.0)
        assert bid == 1

    def test_bucket4_at_100000(self):
        bid, _ = bucket_amount(100_000.0)
        assert bid == 4

    def test_negative_bucket(self):
        bid, log_val = bucket_amount(-500.0)
        assert bid == 1
        assert log_val < 0

    def test_log_formula(self):
        _, log_val = bucket_amount(100.0)
        assert math.isclose(log_val, math.log1p(100.0), rel_tol=1e-9)

    def test_negative_log_formula(self):
        _, log_val = bucket_amount(-500.0)
        assert math.isclose(log_val, -math.log1p(500.0), rel_tol=1e-9)


# ─── FeatureRow ────────────────────────────────────────────────────────────────

class TestFeatureRow:
    def test_frozen(self):
        row = FeatureRow(
            freetext_concat="test",
            entity_hits=["张三"],
            counterparty_hash="abc123",
            amount_bucket=1,
            net_amount_log=4.6,
            cell_types=[CellType.FREETEXT],
        )
        with pytest.raises((AttributeError, TypeError)):
            row.amount_bucket = 2  # type: ignore[misc]

    def test_fields_accessible(self):
        row = FeatureRow(
            freetext_concat="hello",
            entity_hits=[],
            counterparty_hash="",
            amount_bucket=0,
            net_amount_log=0.0,
            cell_types=[],
        )
        assert row.freetext_concat == "hello"
        assert row.entity_hits == []
        assert row.cell_types == []

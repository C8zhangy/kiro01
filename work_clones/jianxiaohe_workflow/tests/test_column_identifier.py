"""测试 column_identifier 模块（步骤 2.2）。"""
from __future__ import annotations

import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from io_layer.column_identifier import (
    ColumnIdentifyResult,
    ColumnMatch,
    ColumnRole,
    MissingRequiredColumnsError,
    identify_columns,
    load_column_overrides,
    save_column_override,
)


def _make_sheet(header: list, data_rows: list[list] | None = None) -> MagicMock:
    """构造模拟 Worksheet。"""
    sheet = MagicMock()
    sheet.title = "Sheet1"
    all_rows = [tuple(header)]
    if data_rows:
        all_rows += [tuple(r) for r in data_rows]

    def iter_rows(min_row=1, max_row=None, values_only=False):
        rows = all_rows[min_row - 1 : max_row]
        return iter(rows)

    sheet.iter_rows.side_effect = iter_rows
    return sheet


class TestAnchorColumns(unittest.TestCase):
    """锚定列精确匹配。"""

    def _standard_sheet(self) -> MagicMock:
        header = ["*交易类型", "*交易信息", "银行", "交易对方名称"]
        return _make_sheet(header)

    def test_all_anchors_matched(self) -> None:
        sheet = self._standard_sheet()
        result = identify_columns(sheet, 1)
        roles = {m.role for m in result.matches}
        self.assertIn(ColumnRole.TRANSACTION_TYPE, roles)
        self.assertIn(ColumnRole.TRANSACTION_INFO, roles)
        self.assertIn(ColumnRole.BANK, roles)
        self.assertIn(ColumnRole.COUNTERPARTY, roles)

    def test_anchor_confidence_is_1(self) -> None:
        sheet = self._standard_sheet()
        result = identify_columns(sheet, 1)
        for m in result.matches:
            if m.role in (
                ColumnRole.TRANSACTION_TYPE,
                ColumnRole.TRANSACTION_INFO,
                ColumnRole.BANK,
                ColumnRole.COUNTERPARTY,
            ):
                self.assertEqual(m.confidence, 1.0)

    def test_header_with_spaces_still_matches(self) -> None:
        header = [" *交易类型 ", "　*交易信息　", " 银行", "交易对方名称 "]
        sheet = _make_sheet(header)
        result = identify_columns(sheet, 1)
        roles = {m.role for m in result.matches}
        self.assertIn(ColumnRole.TRANSACTION_TYPE, roles)
        self.assertIn(ColumnRole.TRANSACTION_INFO, roles)

    def test_missing_required_raises(self) -> None:
        header = ["*交易类型", "银行", "交易对方名称"]  # 缺 *交易信息
        sheet = _make_sheet(header)
        with self.assertRaises(MissingRequiredColumnsError) as ctx:
            identify_columns(sheet, 1)
        self.assertIn("transaction_info", str(ctx.exception))

    def test_missing_required_error_contains_role_name(self) -> None:
        header = ["*交易类型"]
        sheet = _make_sheet(header)
        with self.assertRaises(MissingRequiredColumnsError) as ctx:
            identify_columns(sheet, 1)
        err = ctx.exception
        self.assertTrue(len(err.missing) >= 3)


class TestAuxColumn(unittest.TestCase):
    """辅助列匹配。"""

    def test_aux_column_matched(self) -> None:
        header = ["*交易类型", "*交易信息", "银行", "交易对方名称", "户名"]
        sheet = _make_sheet(header)
        result = identify_columns(sheet, 1)
        roles = {m.role for m in result.matches}
        self.assertIn(ColumnRole.NAME_AUX, roles)

    def test_aux_missing_no_error(self) -> None:
        header = ["*交易类型", "*交易信息", "银行", "交易对方名称"]
        sheet = _make_sheet(header)
        # 不应抛异常
        result = identify_columns(sheet, 1)
        self.assertIsInstance(result, ColumnIdentifyResult)


class TestFingerprintColumns(unittest.TestCase):
    """数据指纹识别。"""

    def _sheet_with_data(self, header: list, data: list[list]) -> MagicMock:
        return _make_sheet(header, data)

    def test_date_column_identified(self) -> None:
        header = ["*交易类型", "*交易信息", "银行", "交易对方名称", "日期列"]
        data = [["a", "b", "c", "d", "2024-01-01"]] * 10
        sheet = self._sheet_with_data(header, data)
        result = identify_columns(sheet, 1)
        roles = {m.role for m in result.matches}
        self.assertIn(ColumnRole.DATE, roles)

    def test_account_vs_serial_distinguished(self) -> None:
        header = ["*交易类型", "*交易信息", "银行", "交易对方名称", "账号", "流水号"]
        data = [
            ["a", "b", "c", "d", "62280012345678901", "TXN20240101001"]
        ] * 15
        sheet = self._sheet_with_data(header, data)
        result = identify_columns(sheet, 1)
        roles = {m.role for m in result.matches}
        self.assertIn(ColumnRole.ACCOUNT_NO, roles)
        self.assertIn(ColumnRole.SERIAL_NO, roles)

    def test_income_expense_balance_by_header(self) -> None:
        header = ["*交易类型", "*交易信息", "银行", "交易对方名称", "收入", "支出", "余额"]
        data = [["a", "b", "c", "d", "100.00", "50.00", "1000.00"]] * 10
        sheet = self._sheet_with_data(header, data)
        result = identify_columns(sheet, 1)
        roles = {m.role for m in result.matches}
        self.assertIn(ColumnRole.INCOME, roles)
        self.assertIn(ColumnRole.EXPENSE, roles)
        self.assertIn(ColumnRole.BALANCE, roles)

    def test_two_date_like_columns_low_confidence_in_needs_confirm(self) -> None:
        header = ["*交易类型", "*交易信息", "银行", "交易对方名称", "日期1", "日期2"]
        data = [["a", "b", "c", "d", "2024-01-01", "2024-02-01"]] * 10
        sheet = self._sheet_with_data(header, data)
        result = identify_columns(sheet, 1)
        # 两列都像日期，DATE 角色只保留一个（置信度高者）
        date_matches = [m for m in result.matches if m.role == ColumnRole.DATE]
        self.assertLessEqual(len(date_matches), 1)

    def test_income_with_empty_values_still_identified(self) -> None:
        header = ["*交易类型", "*交易信息", "银行", "交易对方名称", "收入"]
        data = [["a", "b", "c", "d", "100.00"]] * 8 + [["a", "b", "c", "d", ""]] * 4
        sheet = self._sheet_with_data(header, data)
        result = identify_columns(sheet, 1)
        roles = {m.role for m in result.matches}
        self.assertIn(ColumnRole.INCOME, roles)


class TestNeedsConfirm(unittest.TestCase):
    """低置信度归入 needs_confirm。"""

    def test_low_confidence_in_needs_confirm(self) -> None:
        # 构造一个指纹命中率很低的列（只有 30% 命中）
        header = ["*交易类型", "*交易信息", "银行", "交易对方名称", "余额"]
        data = (
            [["a", "b", "c", "d", "1000.00"]] * 3
            + [["a", "b", "c", "d", "文字"]] * 7
        )
        sheet = _make_sheet(header, data)
        result = identify_columns(sheet, 1)
        # 余额列命中率 0.3，低于 0.7 阈值，应在 needs_confirm 或未识别
        balance_in_confirm = any(m.role == ColumnRole.BALANCE for m in result.needs_confirm)
        balance_in_matches = any(m.role == ColumnRole.BALANCE for m in result.matches)
        # 至少在其中一个列表里，或者未识别（命中率 < 0.3 时不返回）
        self.assertTrue(balance_in_confirm or not balance_in_matches)


class TestCacheOverride(unittest.TestCase):
    """app_meta 缓存读写。"""

    def setUp(self) -> None:
        self.conn = sqlite3.connect(":memory:")

    def tearDown(self) -> None:
        self.conn.close()

    def test_save_and_load(self) -> None:
        save_column_override(self.conn, "file_abc", ColumnRole.DATE, 5)
        overrides = load_column_overrides(self.conn, "file_abc")
        self.assertEqual(overrides[ColumnRole.DATE], 5)

    def test_load_empty(self) -> None:
        overrides = load_column_overrides(self.conn, "nonexistent")
        self.assertEqual(overrides, {})

    def test_cache_used_in_identify(self) -> None:
        # 预存缓存：4 个锚定列
        save_column_override(self.conn, "Sheet1", ColumnRole.TRANSACTION_TYPE, 0)
        save_column_override(self.conn, "Sheet1", ColumnRole.TRANSACTION_INFO, 1)
        save_column_override(self.conn, "Sheet1", ColumnRole.BANK, 2)
        save_column_override(self.conn, "Sheet1", ColumnRole.COUNTERPARTY, 3)

        header = ["*交易类型", "*交易信息", "银行", "交易对方名称"]
        sheet = _make_sheet(header)
        result = identify_columns(sheet, 1, conn=self.conn)
        roles = {m.role for m in result.matches}
        self.assertIn(ColumnRole.TRANSACTION_TYPE, roles)
        self.assertIn(ColumnRole.COUNTERPARTY, roles)

    def test_override_replaces_existing(self) -> None:
        save_column_override(self.conn, "f1", ColumnRole.DATE, 3)
        save_column_override(self.conn, "f1", ColumnRole.DATE, 7)
        overrides = load_column_overrides(self.conn, "f1")
        self.assertEqual(overrides[ColumnRole.DATE], 7)


if __name__ == "__main__":
    unittest.main()

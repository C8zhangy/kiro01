from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from io_layer import excel_reader
from io_layer.excel_reader import (
    ExcelEmptyDataError,
    ExcelFormatError,
    ExcelReadResult,
    ExcelRowLimitError,
    extract_name_from_filename,
    read_excel,
)
from io_layer.sheet_identifier import (
    IdentifyMode,
    NoTargetSheetError,
    identify_target_sheet,
    locate_data_start_row,
)


class ExcelReaderTests(unittest.TestCase):
    """Excel 读取与文件名抽取验收测试。"""

    def test_non_xlsx_file_raises_excel_format_error(self) -> None:
        """非 .xlsx 文件会被拒绝。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            for suffix in (".xls", ".csv", ".txt"):
                file_path = Path(tmp_dir) / f"流水{suffix}"
                file_path.write_text("not xlsx", encoding="utf-8")

                with self.subTest(suffix=suffix):
                    with self.assertRaises(ExcelFormatError):
                        read_excel(file_path)

    def test_normal_xlsx_returns_excel_read_result(self) -> None:
        """正常 .xlsx 会返回可重复遍历 workbook 和抽取姓名。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            file_path = Path(tmp_dir) / "张三_流水.xlsx"
            _save_workbook(file_path, [["银行", "*交易类型"], ["A", None]])

            result = read_excel(file_path)
            try:
                self.assertIsInstance(result, ExcelReadResult)
                self.assertEqual(file_path.resolve(), result.file_path)
                self.assertEqual("张三", result.extracted_name)
                self.assertFalse(result.workbook.read_only)
            finally:
                result.workbook.close()

    def test_empty_workbook_raises_excel_empty_data_error(self) -> None:
        """没有任何有效单元格时视为数据行为空。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            file_path = Path(tmp_dir) / "empty.xlsx"
            Workbook().save(file_path)

            with self.assertRaises(ExcelEmptyDataError):
                read_excel(file_path)

    def test_row_limit_raises_excel_row_limit_error(self) -> None:
        """实际非空行达到上限时拒绝读取。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            file_path = Path(tmp_dir) / "limit.xlsx"
            _save_workbook(file_path, [["A"], ["B"], ["C"]])
            original_limit = excel_reader.EXCEL_ROW_LIMIT
            excel_reader.EXCEL_ROW_LIMIT = 3
            try:
                with self.assertRaises(ExcelRowLimitError):
                    read_excel(file_path)
            finally:
                excel_reader.EXCEL_ROW_LIMIT = original_limit

    def test_extract_name_from_filename(self) -> None:
        """文件名开头的 2-4 字中文姓名会被抽取。"""
        self.assertEqual("张三", extract_name_from_filename(Path("张三_流水.xlsx")))
        self.assertEqual("李四", extract_name_from_filename(Path("李四-2024账单.xlsx")))
        self.assertEqual("", extract_name_from_filename(Path("account.xlsx")))


class SheetIdentifierTests(unittest.TestCase):
    """工作表识别验收测试。"""

    def test_classify_mode_selects_sheet_with_empty_target_column(self) -> None:
        """分类模式选中含空 *交易类型 列的工作表。"""
        workbook = _workbook_with_rows(
            [["银行", " *交易类型 ", "交易对方名称"], ["A", None, "B"]]
        )

        result = identify_target_sheet(workbook, IdentifyMode.CLASSIFY)

        self.assertEqual("Sheet", result.sheet_name)
        self.assertEqual(1, result.header_row)
        self.assertEqual(2, result.data_start_row)

    def test_classify_skips_non_empty_target_column_sample_selects_it(self) -> None:
        """分类模式跳过已填列，样本入库模式允许已填列。"""
        workbook = _workbook_with_rows([["银行", "*交易类型"], ["A", "工资"]])

        with self.assertRaises(NoTargetSheetError):
            identify_target_sheet(workbook, IdentifyMode.CLASSIFY)
        result = identify_target_sheet(workbook, IdentifyMode.SAMPLE_IMPORT)

        self.assertEqual("Sheet", result.sheet_name)

    def test_multiple_sheets_with_one_target_succeeds(self) -> None:
        """多工作表中仅一个目标表时成功。"""
        workbook = Workbook()
        workbook.active.append(["银行"])
        target = workbook.create_sheet("target")
        target.append(["银行", "*交易类型"])
        target.append(["A", None])

        result = identify_target_sheet(workbook, IdentifyMode.CLASSIFY)

        self.assertEqual("target", result.sheet_name)

    def test_multiple_targets_return_first_for_compatibility(self) -> None:
        """多个目标工作表时单表接口保持兼容返回第一个。"""
        workbook = Workbook()
        workbook.active.append(["*交易类型"])
        second = workbook.create_sheet("second")
        second.append([" *交易类型 "])

        result = identify_target_sheet(workbook, IdentifyMode.CLASSIFY)

        self.assertEqual("Sheet", result.sheet_name)

    def test_zero_target_raises_no_target_sheet_error(self) -> None:
        """没有目标工作表会被拒绝。"""
        workbook = _workbook_with_rows([["银行"], ["A"]])

        with self.assertRaises(NoTargetSheetError):
            identify_target_sheet(workbook, IdentifyMode.CLASSIFY)

    def test_header_in_first_third_and_fifth_row_is_located(self) -> None:
        """前 5 行内任意表头位置都能定位。"""
        for header_row in (1, 3, 5):
            with self.subTest(header_row=header_row):
                rows = [["备注"] for _ in range(header_row - 1)]
                rows.append(["银行", "*交易类型"])
                workbook = _workbook_with_rows(rows)

                located = locate_data_start_row(workbook.active)

                self.assertEqual((header_row, header_row + 1), located)


def _save_workbook(file_path: Path, rows: list[list[object]]) -> None:
    workbook = _workbook_with_rows(rows)
    workbook.save(file_path)


def _workbook_with_rows(rows: list[list[object]]) -> Workbook:
    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    return workbook


if __name__ == "__main__":
    unittest.main()

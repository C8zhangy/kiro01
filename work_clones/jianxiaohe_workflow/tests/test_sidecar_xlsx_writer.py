"""tests/test_sidecar_xlsx_writer.py — 边车xlsx写入测试"""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook
from openpyxl.styles import PatternFill

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from io_layer.sidecar_xlsx_writer import (
    RowDecision,
    SidecarWriteResult,
    _generate_output_filename,
    _has_existing_label,
    _is_grey_row,
    write_sidecar_xlsx,
)


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _make_source_xlsx(tmp_dir: Path, grey_rows: list[int] | None = None,
                      existing_label_rows: list[int] | None = None,
                      extra_sheet: bool = False) -> Path:
    """创建测试用 xlsx，表头在第1行，数据从第2行开始，共10行数据。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "流水"
    # 表头：col1=*交易类型, col2=*交易信息, col3=金额
    ws.cell(1, 1, "*交易类型")
    ws.cell(1, 2, "*交易信息")
    ws.cell(1, 3, "金额")
    for r in range(2, 12):  # 10行数据
        ws.cell(r, 3, r * 100)
    if grey_rows:
        grey_fill = PatternFill(fill_type="solid", fgColor="D9D9D9")
        for r in grey_rows:
            for c in range(1, 4):
                ws.cell(r, c).fill = grey_fill
    if existing_label_rows:
        for r in existing_label_rows:
            ws.cell(r, 1, "已有标注")
    if extra_sheet:
        ws2 = wb.create_sheet("其他")
        ws2.cell(1, 1, "保留内容")
    src = tmp_dir / "test_source.xlsx"
    wb.save(src)
    return src


def _make_decisions(rows: list[int]) -> list[RowDecision]:
    return [
        RowDecision(row_index=r, label=f"类型{r}", info=f"信息{r}",
                    confidence=80, trace=f"trace{r}")
        for r in rows
    ]


class TestGenerateOutputFilename(unittest.TestCase):
    def test_format(self) -> None:
        src = Path("some/dir/账单.xlsx")
        name = _generate_output_filename(src)
        self.assertRegex(name, r"^\[\d{8}_\d{6}\]账单\.监小盒\.xlsx$")


class TestIsGreyRow(unittest.TestCase):
    def test_grey_detected(self) -> None:
        wb = Workbook()
        ws = wb.active
        ws.cell(1, 1).fill = PatternFill(fill_type="solid", fgColor="D9D9D9")
        self.assertTrue(_is_grey_row(ws, 1))

    def test_non_grey(self) -> None:
        wb = Workbook()
        ws = wb.active
        ws.cell(1, 1, "hello")
        self.assertFalse(_is_grey_row(ws, 1))


class TestHasExistingLabel(unittest.TestCase):
    def test_has_value(self) -> None:
        wb = Workbook()
        ws = wb.active
        ws.cell(1, 1, "已标注")
        self.assertTrue(_has_existing_label(ws, 1, 1))

    def test_empty(self) -> None:
        wb = Workbook()
        ws = wb.active
        self.assertFalse(_has_existing_label(ws, 1, 1))


class TestWriteSidecarXlsx(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        (self.tmp_dir / "02 原始文件").mkdir()
        (self.tmp_dir / "03 打标分类").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, src: Path, decisions: list[RowDecision],
             grey_rows: list[int] | None = None,
             existing_label_rows: list[int] | None = None,
             extra_sheet: bool = False) -> SidecarWriteResult:
        return write_sidecar_xlsx(
            source_path=src,
            decisions=decisions,
            target_sheet_name="流水",
            header_row=1,
            data_start_row=2,
            col_type_idx=1,
            col_info_idx=2,
            base_dir=self.tmp_dir,
        )

    def test_normal_write_10_rows(self) -> None:
        src = _make_source_xlsx(self.tmp_dir)
        decisions = _make_decisions(list(range(2, 12)))
        result = self._run(src, decisions)
        self.assertEqual(result.rows_written, 10)
        self.assertEqual(result.rows_skipped, 0)
        self.assertTrue(result.output_path.exists())
        # 验证可打开且值正确
        from openpyxl import load_workbook as lw
        wb2 = lw(result.output_path)
        ws2 = wb2["流水"]
        self.assertEqual(ws2.cell(2, 1).value, "类型2")
        self.assertEqual(ws2.cell(2, 2).value, "信息2")
        self.assertEqual(ws2.cell(2, 4).value, 80)   # *置信度 在 col4
        self.assertEqual(ws2.cell(2, 5).value, "trace2")  # *决策依据 在 col5
        wb2.close()

    def test_grey_row_skipped(self) -> None:
        src = _make_source_xlsx(self.tmp_dir, grey_rows=[3])
        decisions = _make_decisions(list(range(2, 12)))
        result = self._run(src, decisions)
        self.assertEqual(result.rows_written, 9)
        self.assertEqual(result.rows_skipped, 1)
        from openpyxl import load_workbook as lw
        wb2 = lw(result.output_path)
        ws2 = wb2["流水"]
        self.assertIsNone(ws2.cell(3, 1).value)
        wb2.close()

    def test_existing_label_preserved(self) -> None:
        src = _make_source_xlsx(self.tmp_dir, existing_label_rows=[4])
        decisions = _make_decisions(list(range(2, 12)))
        result = self._run(src, decisions)
        from openpyxl import load_workbook as lw
        wb2 = lw(result.output_path)
        ws2 = wb2["流水"]
        self.assertEqual(ws2.cell(4, 1).value, "已有标注")
        self.assertEqual(ws2.cell(4, 4).value, -1)
        wb2.close()

    def test_source_md5_unchanged(self) -> None:
        src = _make_source_xlsx(self.tmp_dir)
        md5_before = _md5(src)
        self._run(src, _make_decisions(list(range(2, 12))))
        self.assertEqual(_md5(src), md5_before)

    def test_backup_md5_matches_source(self) -> None:
        src = _make_source_xlsx(self.tmp_dir)
        md5_src = _md5(src)
        result = self._run(src, _make_decisions(list(range(2, 12))))
        self.assertEqual(_md5(result.backup_path), md5_src)

    def test_output_filename_format(self) -> None:
        src = _make_source_xlsx(self.tmp_dir)
        result = self._run(src, _make_decisions(list(range(2, 12))))
        self.assertRegex(result.output_path.name,
                         r"^\[\d{8}_\d{6}\]test_source\.监小盒\.xlsx$")

    def test_output_in_correct_dir(self) -> None:
        src = _make_source_xlsx(self.tmp_dir)
        result = self._run(src, _make_decisions(list(range(2, 12))))
        self.assertEqual(result.output_path.parent, self.tmp_dir / "03 打标分类")

    def test_backup_in_correct_dir(self) -> None:
        src = _make_source_xlsx(self.tmp_dir)
        result = self._run(src, _make_decisions(list(range(2, 12))))
        self.assertEqual(result.backup_path.parent, self.tmp_dir / "02 原始文件")

    def test_extra_sheet_preserved(self) -> None:
        src = _make_source_xlsx(self.tmp_dir, extra_sheet=True)
        result = self._run(src, _make_decisions(list(range(2, 12))))
        from openpyxl import load_workbook as lw
        wb2 = lw(result.output_path)
        self.assertIn("其他", wb2.sheetnames)
        self.assertEqual(wb2["其他"].cell(1, 1).value, "保留内容")
        wb2.close()

    def test_conditional_format_applied(self) -> None:
        src = _make_source_xlsx(self.tmp_dir)
        result = self._run(src, _make_decisions(list(range(2, 12))))
        from openpyxl import load_workbook as lw
        wb2 = lw(result.output_path)
        ws2 = wb2["流水"]
        self.assertTrue(len(ws2.conditional_formatting._cf_rules) > 0)
        wb2.close()

    def test_atomic_write_no_tmp_residue(self) -> None:
        src = _make_source_xlsx(self.tmp_dir)
        result = self._run(src, _make_decisions(list(range(2, 12))))
        tmp_files = list((self.tmp_dir / "03 打标分类").glob("*.tmp"))
        self.assertEqual(tmp_files, [])

    def test_file_not_found(self) -> None:
        with self.assertRaises(FileNotFoundError):
            write_sidecar_xlsx(
                source_path=self.tmp_dir / "nonexistent.xlsx",
                decisions=[],
                target_sheet_name="流水",
                header_row=1,
                data_start_row=2,
                col_type_idx=1,
                col_info_idx=2,
                base_dir=self.tmp_dir,
            )

    def test_header_written(self) -> None:
        src = _make_source_xlsx(self.tmp_dir)
        result = self._run(src, _make_decisions(list(range(2, 12))))
        from openpyxl import load_workbook as lw
        wb2 = lw(result.output_path)
        ws2 = wb2["流水"]
        self.assertEqual(ws2.cell(1, 4).value, "*置信度")
        self.assertEqual(ws2.cell(1, 5).value, "*决策依据")
        wb2.close()


if __name__ == "__main__":
    unittest.main()

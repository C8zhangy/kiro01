"""tests/test_sidecar_json_writer.py — JSON trace 边车写入测试"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from io_layer.sidecar_json_writer import (
    JsonTraceRow,
    JsonWriteResult,
    _build_output_filename,
    _should_include_detail,
    write_sidecar_json,
)


def _detail(channel: str) -> dict[str, object]:
    """构造含通道明细的测试 detail。"""
    return {"channels": {channel: {"top1_id": "s_001", "score": 0.82}}}


def _row(
    row_index: int,
    confidence: int,
    detail: dict[str, object] | None = None,
    trace_text: str = "相似: 张三/工商银行/工资(95%)",
) -> JsonTraceRow:
    """构造测试用 JSON trace 行。"""
    return JsonTraceRow(
        row_index=row_index,
        level="high" if confidence >= 71 else "medium",
        label="工资收入" if confidence >= 71 else None,
        confidence=confidence,
        topk_ids=("s_001", "s_002", "s_003"),
        main_score=0.82,
        trace_text=trace_text,
        detail=detail,
    )


class TestSidecarJsonWriter(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(
        self,
        rows: list[JsonTraceRow],
        trace_level: str = "summary",
    ) -> tuple[JsonWriteResult, dict[str, object]]:
        result = write_sidecar_json(
            source_path=self.tmp_dir / "原文件名.xlsx",
            rows=rows,
            trace_level=trace_level,
            output_dir=self.tmp_dir,
        )
        data = json.loads(result.output_path.read_text(encoding="utf-8"))
        return result, data

    def test_summary_writes_parseable_json_and_detail_distribution(self) -> None:
        rows = [_row(1, 95, _detail("bm25")), _row(2, 84, _detail("entity"))]
        result, data = self._write(rows)

        self.assertTrue(result.output_path.exists())
        self.assertEqual(result.total_rows, 2)
        self.assertEqual(result.detail_rows, 1)
        self.assertEqual(data["source_file"], "原文件名.xlsx")
        self.assertEqual(data["trace_level"], "summary")
        self.assertEqual(data["total_rows"], 2)
        self.assertEqual(len(data["rows"]), 2)
        high_row, low_row = data["rows"]
        self.assertIsNone(high_row["detail"])
        self.assertIsNotNone(low_row["detail"])
        self.assertIn("channels", low_row["detail"])

    def test_full_writes_detail_for_all_rows(self) -> None:
        rows = [_row(1, 95, _detail("bm25")), _row(2, 85, _detail("entity"))]
        result, data = self._write(rows, trace_level="full")

        self.assertEqual(result.detail_rows, 2)
        for row in data["rows"]:
            self.assertIsNotNone(row["detail"])

    def test_zero_rows_writes_empty_rows_array(self) -> None:
        result, data = self._write([])

        self.assertEqual(result.total_rows, 0)
        self.assertEqual(result.detail_rows, 0)
        self.assertEqual(data["rows"], [])

    def test_summary_boundary_85_omits_detail(self) -> None:
        _, data = self._write([_row(1, 85, _detail("bm25"))])

        self.assertIsNone(data["rows"][0]["detail"])

    def test_summary_boundary_84_includes_detail(self) -> None:
        _, data = self._write([_row(1, 84, _detail("bm25"))])

        self.assertIsNotNone(data["rows"][0]["detail"])

    def test_invalid_trace_level_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            write_sidecar_json(
                source_path=self.tmp_dir / "原文件名.xlsx",
                rows=[],
                trace_level="invalid",
                output_dir=self.tmp_dir,
            )

    def test_atomic_write_failure_leaves_no_target_or_tmp(self) -> None:
        rows = [_row(1, 84, _detail("bm25"))]
        with patch("bootstrap.atomic_writer.os.replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                self._write(rows)

        self.assertEqual(list(self.tmp_dir.glob("*.tmp")), [])
        self.assertEqual(list(self.tmp_dir.glob("*.json")), [])

    def test_output_filename_supports_chinese_and_spaces(self) -> None:
        name = _build_output_filename(Path("some/流水 表 2026.xlsx"))

        self.assertRegex(name, r"^\[\d{8}_\d{6}\]流水 表 2026\.监小盒\.json$")

    def test_trace_text_with_special_chars_is_valid_json(self) -> None:
        trace_text = '相似: "张三"\n规则#12: 含"转存"+金额>5万'
        _, data = self._write([_row(1, 84, _detail("bm25"), trace_text)])

        self.assertEqual(data["rows"][0]["trace_text"], trace_text)

    def test_summary_fields_are_present(self) -> None:
        _, data = self._write([_row(5, 95, _detail("bm25"))])

        row = data["rows"][0]
        for key in (
            "row_index",
            "level",
            "label",
            "confidence",
            "topk_ids",
            "main_score",
            "trace_text",
        ):
            self.assertIn(key, row)


class TestShouldIncludeDetail(unittest.TestCase):
    def test_summary_threshold(self) -> None:
        self.assertFalse(_should_include_detail(85, "summary"))
        self.assertTrue(_should_include_detail(84, "summary"))

    def test_full(self) -> None:
        self.assertTrue(_should_include_detail(100, "full"))

    def test_invalid(self) -> None:
        with self.assertRaises(ValueError):
            _should_include_detail(100, "bad")


if __name__ == "__main__":
    unittest.main()

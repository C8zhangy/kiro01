"""tests/test_panel_classify.py — BUG-010 分类打标面板单元测试"""
from __future__ import annotations

import queue
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

# 确保 src 在路径中
_ROOT = Path(__file__).parent.parent
_SRC = _ROOT / "src"
for _p in (_ROOT, _SRC):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from src.ui.panel_classify import (
    TaskSummary,
    _summary_message,
    classify_worker,
    _RESULT_PREFIX,
    _SUMMARY_PREFIX,
)


# ---------------------------------------------------------------------------
# 辅助：构造最小化 PanelClassify（跳过 tkinter 布局）
# ---------------------------------------------------------------------------

def _make_panel():
    """构造最小化 PanelClassify，跳过 tkinter。"""
    from src.ui.panel_classify import PanelClassify
    with patch.object(PanelClassify, "_build_ui"):
        panel = PanelClassify.__new__(PanelClassify)
        panel._parent = MagicMock()
        panel._mw = MagicMock()
        panel._selected_files = []
        panel._result_path = None
        panel._progress_bus = None
        panel._orchestrator = None
        panel._running = False
        panel._file_total = 0
        panel._file_done = 0
        panel._summary_total = 0
        panel._summary_labeled = 0
        panel._summary_blank = 0
        return panel


# ---------------------------------------------------------------------------
# _merge_summary
# ---------------------------------------------------------------------------

class TestMergeSummary:
    def test_valid_payload(self):
        panel = _make_panel()
        panel._merge_summary("total=10;labeled=7;blank=3")
        assert panel._summary_total == 10
        assert panel._summary_labeled == 7
        assert panel._summary_blank == 3

    def test_accumulates_across_calls(self):
        panel = _make_panel()
        panel._merge_summary("total=5;labeled=3;blank=2")
        panel._merge_summary("total=5;labeled=4;blank=1")
        assert panel._summary_total == 10
        assert panel._summary_labeled == 7
        assert panel._summary_blank == 3

    def test_invalid_payload_no_crash(self):
        panel = _make_panel()
        panel._merge_summary("garbage")
        assert panel._summary_total == 0

    def test_partial_payload(self):
        panel = _make_panel()
        panel._merge_summary("total=8")
        assert panel._summary_total == 8
        assert panel._summary_labeled == 0


# ---------------------------------------------------------------------------
# _handle_progress_event
# ---------------------------------------------------------------------------

class TestHandleProgressEvent:
    def _make_event(self, name: str, file_path: str = "a.xlsx", pct: int = 0, msg: str = "", error=None):
        from src.pipeline.progress_bus import EventType, ProgressEvent
        return ProgressEvent(event_type=EventType(name), file_path=file_path, progress_pct=pct, message=msg, error=error)

    def test_file_start_updates_file_progress(self):
        panel = _make_panel()
        panel._file_total = 2
        panel._handle_progress_event(self._make_event("file_start", "a.xlsx"))
        panel._mw.set_file_progress.assert_called_once_with(1, 2)

    def test_file_done_increments_counter(self):
        panel = _make_panel()
        panel._file_total = 3
        panel._handle_progress_event(self._make_event("file_done", "a.xlsx", pct=100))
        assert panel._file_done == 1
        panel._mw.set_file_progress.assert_called_once_with(1, 3)

    def test_file_failed_increments_counter(self):
        panel = _make_panel()
        panel._file_total = 2
        panel._handle_progress_event(self._make_event("file_failed", "a.xlsx", error="oops"))
        assert panel._file_done == 1

    def test_progress_result_path_extracted(self):
        panel = _make_panel()
        msg = f"{_RESULT_PREFIX}/tmp/result.xlsx"
        panel._handle_progress_event(self._make_event("progress", "a.xlsx", pct=100, msg=msg))
        assert panel._result_path == Path("/tmp/result.xlsx")

    def test_progress_summary_merged(self):
        panel = _make_panel()
        msg = f"{_SUMMARY_PREFIX}total=5;labeled=4;blank=1"
        panel._handle_progress_event(self._make_event("progress", "a.xlsx", pct=100, msg=msg))
        assert panel._summary_total == 5

    def test_batch_done_calls_finish(self):
        panel = _make_panel()
        panel._running = True
        panel._btn_start = MagicMock()
        panel._btn_cancel = MagicMock()
        panel._btn_open = MagicMock()
        panel._summary_var = MagicMock()
        panel._handle_progress_event(self._make_event("batch_done"))
        panel._mw.append_log.assert_called()

    def test_cancelled_resets_state(self):
        panel = _make_panel()
        panel._running = True
        panel._btn_start = MagicMock()
        panel._btn_cancel = MagicMock()
        panel._handle_progress_event(self._make_event("cancelled"))
        assert not panel._running


# ---------------------------------------------------------------------------
# _summary_message
# ---------------------------------------------------------------------------

class TestSummaryMessage:
    def test_format(self):
        summary = SimpleNamespace(total_rows=10, labeled_count=8, blank_count=2)
        msg = _summary_message(summary)
        assert msg.startswith(_SUMMARY_PREFIX)
        assert "total=10" in msg
        assert "labeled=8" in msg
        assert "blank=2" in msg


# ---------------------------------------------------------------------------
# classify_worker — mock 所有外部 IO
# ---------------------------------------------------------------------------

class TestClassifyWorker:
    def _make_queue(self):
        return queue.Queue(maxsize=200)

    def _mock_decision(self):
        from src.decision.trace_builder import DecisionTrace
        from src.decision.decision_pipeline import RowDecision
        trace = DecisionTrace(row_index=0, level="high", confidence=80, label="工资", topk_ids=("1",))
        return RowDecision(row_index=0, label="工资", confidence=80, is_blank=False, info="某公司", trace=trace)

    def _mock_summary(self):
        from src.decision.decision_pipeline import ClassifySummary
        return ClassifySummary(
            total_rows=1, labeled_count=1, blank_count=0,
            confidence_distribution={"high": 1, "medium": 0, "low": 0},
            label_distribution={"工资": 1},
        )

    def _mock_sidecar_result(self, tmp_path: Path):
        from src.io_layer.sidecar_xlsx_writer import SidecarWriteResult
        out = tmp_path / "result.xlsx"
        out.write_bytes(b"")
        return SidecarWriteResult(output_path=out, backup_path=tmp_path / "bak.xlsx", rows_written=1, rows_skipped=0)

    def _common_patches(self, tmp_path, decision, summary, sidecar):
        return [
            patch("src.ui.panel_classify._default_base_dir", return_value=tmp_path),
            patch("src.ui.panel_classify._ensure_sidecar_dirs"),
            patch("src.ui.panel_classify._prepare_classify_data", return_value={
                "sheet_name": "Sheet1", "rows": [{}], "header_row": 1,
                "data_start_row": 2, "first_3_rows": [], "subject_label": "个人",
                "subject_kind": "personal", "account_no": "123",
                "col_map": {}, "col_type_idx": 1, "col_info_idx": 2,
                "row_numbers": [2],
            }),
            patch("src.ui.panel_classify._run_pipeline", return_value=([decision], summary)),
            patch("src.ui.panel_classify._write_sidecar", return_value=sidecar),
        ]

    def test_worker_emits_result_path_event(self, tmp_path):
        """classify_worker 完成后队列中含 RESULT_PATH 消息。"""
        q = self._make_queue()
        decision = self._mock_decision()
        summary = self._mock_summary()
        sidecar = self._mock_sidecar_result(tmp_path)
        mock_conn = MagicMock()

        patches = self._common_patches(tmp_path, decision, summary, sidecar)
        with (
            patches[0], patches[1], patches[2], patches[3], patches[4],
            patch("src.bootstrap.sqlite_schema.init_database", return_value=mock_conn),
            patch("src.decision._task_history_helpers.create_classify_task", return_value=1),
        ):
            classify_worker(str(tmp_path / "test.xlsx"), q)

        messages = []
        while not q.empty():
            messages.append(q.get_nowait().message)

        result_msgs = [m for m in messages if m.startswith(_RESULT_PREFIX)]
        assert result_msgs, f"未找到 RESULT_PATH 消息，实际消息: {messages}"

    def test_worker_emits_summary_event(self, tmp_path):
        """classify_worker 完成后队列中含 SUMMARY 消息。"""
        q = self._make_queue()
        decision = self._mock_decision()
        summary = self._mock_summary()
        sidecar = self._mock_sidecar_result(tmp_path)
        mock_conn = MagicMock()

        patches = self._common_patches(tmp_path, decision, summary, sidecar)
        with (
            patches[0], patches[1], patches[2], patches[3], patches[4],
            patch("src.bootstrap.sqlite_schema.init_database", return_value=mock_conn),
            patch("src.decision._task_history_helpers.create_classify_task", return_value=1),
        ):
            classify_worker(str(tmp_path / "test.xlsx"), q)

        messages = []
        while not q.empty():
            messages.append(q.get_nowait().message)

        summary_msgs = [m for m in messages if m.startswith(_SUMMARY_PREFIX)]
        assert summary_msgs, f"未找到 SUMMARY 消息，实际消息: {messages}"

    def test_worker_exception_propagates(self, tmp_path):
        """classify_worker 内部异常应向上抛出，并回滚连接。"""
        q = self._make_queue()
        mock_conn = MagicMock()

        with (
            patch("src.ui.panel_classify._default_base_dir", return_value=tmp_path),
            patch("src.ui.panel_classify._ensure_sidecar_dirs"),
            patch("src.ui.panel_classify._prepare_classify_data", side_effect=ValueError("测试异常")),
            patch("src.bootstrap.sqlite_schema.init_database", return_value=mock_conn),
        ):
            with pytest.raises(ValueError, match="测试异常"):
                classify_worker(str(tmp_path / "test.xlsx"), q)

        mock_conn.rollback.assert_called_once()
        mock_conn.close.assert_called_once()


# ---------------------------------------------------------------------------
# on_cancel 接入 orchestrator
# ---------------------------------------------------------------------------

class TestOnCancel:
    def test_cancel_calls_orchestrator(self):
        panel = _make_panel()
        panel._running = True
        panel._btn_start = MagicMock()
        panel._btn_cancel = MagicMock()
        mock_orch = MagicMock()
        mock_orch.is_running.return_value = True
        panel._orchestrator = mock_orch

        panel.on_cancel()

        mock_orch.cancel.assert_called_once()
        assert not panel._running

    def test_cancel_no_orchestrator_no_crash(self):
        panel = _make_panel()
        panel._running = True
        panel._btn_start = MagicMock()
        panel._btn_cancel = MagicMock()
        panel._orchestrator = None

        panel.on_cancel()  # 不应抛出
        assert not panel._running

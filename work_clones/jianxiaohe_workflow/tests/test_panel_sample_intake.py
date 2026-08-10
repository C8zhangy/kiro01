"""测试 5.2-intake-panel：样本入库面板。"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import Workbook

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" and not os.environ.get("DISPLAY"),
    reason="需要图形环境",
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


class _DummyMainWindow:
    def __init__(self) -> None:
        self.logs: list[str] = []
        self.file_progress: list[tuple[int, int]] = []

    def append_log(self, message: str) -> None:
        self.logs.append(message)

    def set_file_progress(self, current: int, total: int) -> None:
        self.file_progress.append((current, total))

    def reset_progress(self) -> None:
        self.file_progress.clear()


def _make_root():
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    return root


def _make_panel(root, monkeypatch, tmp_path):
    from tkinter import ttk
    from src.bootstrap.sqlite_schema import init_database
    from src.ui.panel_sample_intake import PanelSampleIntake

    db_path = tmp_path / "test.db"

    def _open_default_connection(self):
        return init_database(db_path)

    monkeypatch.setattr(PanelSampleIntake, "_open_default_connection", _open_default_connection)
    frame = ttk.Frame(root)
    frame.pack()
    return PanelSampleIntake(frame, _DummyMainWindow()), db_path


def test_main_window_mounts_intake_panel(monkeypatch, tmp_path):
    import tkinter as tk
    from src.bootstrap.sqlite_schema import init_database
    from src.ui.panel_sample_intake import PanelSampleIntake

    db_path = tmp_path / "mounted.db"
    monkeypatch.setattr(
        PanelSampleIntake,
        "_open_default_connection",
        lambda self: init_database(db_path),
    )
    from src.ui.main_window import MainWindow

    root = _make_root()
    try:
        mw = MainWindow(root)
        assert isinstance(mw.panel_intake, PanelSampleIntake)
        assert mw.panel_intake._btn_start.cget("text") == "开始入库"
    finally:
        root.destroy()


def test_empty_guidance_visible_then_hidden(monkeypatch, tmp_path):
    from src.bootstrap.sqlite_schema import init_database

    root = _make_root()
    try:
        panel, db_path = _make_panel(root, monkeypatch, tmp_path)
        assert "历史已人工标注文件" in panel._guidance_var.get()
        conn = init_database(db_path)
        try:
            conn.execute("INSERT INTO import_batches (batch_id, source_file) VALUES ('b1', 'f.xlsx')")
            bid = conn.execute("SELECT id FROM import_batches WHERE batch_id='b1'").fetchone()[0]
            conn.execute(
                "INSERT INTO samples (import_batch_id, source_file, row_index, subject_kind, dedup_key, freetext_concat, label_source)"
                " VALUES (?, 'f.xlsx', 1, 'personal', 'k1', 'x', 'human')",
                (bid,),
            )
            conn.commit()
            panel.check_empty_guidance(conn)
            assert panel._guidance_label.winfo_manager() == ""
        finally:
            conn.close()
    finally:
        root.destroy()


def test_select_non_xlsx_is_rejected(monkeypatch, tmp_path):
    from tkinter import filedialog, messagebox

    root = _make_root()
    try:
        panel, _ = _make_panel(root, monkeypatch, tmp_path)
        warnings: list[tuple[str, str]] = []
        monkeypatch.setattr(filedialog, "askopenfilenames", lambda **kwargs: [str(tmp_path / "a.txt")])
        monkeypatch.setattr(messagebox, "showwarning", lambda title, msg: warnings.append((title, msg)))
        panel.on_select_files()
        assert panel._selected_files == []
        assert warnings and ".xlsx" in warnings[0][1]
    finally:
        root.destroy()


def test_conflict_dialog_attempts(monkeypatch, tmp_path):
    root = _make_root()
    try:
        panel, _ = _make_panel(root, monkeypatch, tmp_path)
        seen: list[str] = []
        root.after(50, lambda: _click_dialog_button(root, "拒绝入库", seen))
        assert panel.show_conflict_dialog([{"row_index": 2}], 1) == "reject"
        assert "跳过冲突行其余入库" not in seen
        seen.clear()
        root.after(50, lambda: _click_dialog_button(root, "跳过冲突行其余入库", seen))
        assert panel.show_conflict_dialog([{"row_index": 2}], 2) == "skip_conflict"
        assert "跳过冲突行其余入库" in seen
    finally:
        root.destroy()


def test_show_overwrite_confirm_displays_row_count(monkeypatch, tmp_path):
    root = _make_root()
    try:
        panel, _ = _make_panel(root, monkeypatch, tmp_path)
        labels: list[str] = []
        root.after(50, lambda: _click_dialog_button(root, "确认覆盖", labels))
        ok = panel.show_overwrite_confirm([{"row_index": 3}, {"row_index": 5}])
        assert ok
        assert any("2 行" in text for text in labels)
    finally:
        root.destroy()


def test_classify_file_detection_is_specific(tmp_path):
    from src.ui.sample_intake_loader import is_classify_file

    assert is_classify_file(tmp_path / "03 打标分类" / "账单.xlsx")
    assert is_classify_file(tmp_path / "[20240101_010101]账单.监小盒.xlsx")
    assert not is_classify_file(tmp_path / "监小盒说明.xlsx")


def test_process_file_summary_uses_engine_skipped_conflict(monkeypatch, tmp_path):
    import src.dedup.dedup_engine as engine
    from src.bootstrap.sqlite_schema import init_database
    from src.ui import panel_sample_intake as module
    from src.ui.panel_sample_intake import IntakeSummary
    from src.ui.sample_intake_loader import IntakeFileData

    root = _make_root()
    try:
        panel, db_path = _make_panel(root, monkeypatch, tmp_path)
        prepared = IntakeFileData(tmp_path / "a.xlsx", "Sheet", 2, 5, [], "个人", False, [object()], 1)
        monkeypatch.setattr(module, "prepare_intake_file", lambda conn, path: prepared)
        monkeypatch.setattr(module, "detect_overwrite_need_confirm", lambda conn, rows: [])
        monkeypatch.setattr(engine, "detect_label_conflict", lambda conn, rows: [{"row_index": 2}])
        monkeypatch.setattr(
            engine,
            "ingest_samples",
            lambda *args, **kwargs: SimpleNamespace(
                inserted=2, overwritten=0, skipped_conflict=3, need_confirm=[]
            ),
        )
        panel._conflict_attempt = 2
        monkeypatch.setattr(panel, "show_preview_dialog", lambda info: True)
        monkeypatch.setattr(panel, "show_conflict_dialog", lambda conflicts, attempt: "skip_conflict")
        conn = init_database(db_path)
        try:
            assert panel._process_file(conn, tmp_path / "a.xlsx") == IntakeSummary(2, 3, 3)
        finally:
            conn.close()
    finally:
        root.destroy()


def test_process_file_force_overwrite_after_confirm(monkeypatch, tmp_path):
    import src.dedup.dedup_engine as engine
    from src.bootstrap.sqlite_schema import init_database
    from src.ui import panel_sample_intake as module
    from src.ui.sample_intake_loader import IntakeFileData

    root = _make_root()
    try:
        panel, db_path = _make_panel(root, monkeypatch, tmp_path)
        prepared = IntakeFileData(tmp_path / "a.xlsx", "Sheet", 2, 1, [], "个人", True, [object()], 0)
        calls: list[bool] = []
        monkeypatch.setattr(module, "prepare_intake_file", lambda conn, path: prepared)
        monkeypatch.setattr(module, "detect_overwrite_need_confirm", lambda conn, rows: [{"row_index": 4}])
        monkeypatch.setattr(engine, "detect_label_conflict", lambda conn, rows: [])

        def _fake_ingest(*args, **kwargs):
            calls.append(bool(kwargs["force_overwrite_human"]))
            return SimpleNamespace(inserted=0, overwritten=1, skipped_conflict=0, need_confirm=[])

        monkeypatch.setattr(engine, "ingest_samples", _fake_ingest)
        monkeypatch.setattr(panel, "show_preview_dialog", lambda info: True)
        monkeypatch.setattr(panel, "show_classify_source_confirm", lambda: True)
        monkeypatch.setattr(panel, "show_overwrite_confirm", lambda need: True)
        conn = init_database(db_path)
        try:
            panel._process_file(conn, tmp_path / "a.xlsx")
            assert calls == [True]
        finally:
            conn.close()
    finally:
        root.destroy()


def test_start_intake_ingests_selected_xlsx(monkeypatch, tmp_path):
    from src.bootstrap.sqlite_schema import init_database

    root = _make_root()
    try:
        panel, db_path = _make_panel(root, monkeypatch, tmp_path)
        xlsx = tmp_path / "张三_历史.xlsx"
        _save_intake_workbook(xlsx)
        panel._selected_files = [xlsx]
        monkeypatch.setattr(panel, "show_preview_dialog", lambda info: True)
        monkeypatch.setattr(panel, "show_classify_source_confirm", lambda: True)
        monkeypatch.setattr(panel, "show_overwrite_confirm", lambda need: True)
        panel.on_start_intake()
        conn = init_database(db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
            assert count == 1
            assert "入库 1 行" in panel._summary_var.get()
            assert panel._mw.file_progress[-1] == (1, 1)
        finally:
            conn.close()
    finally:
        root.destroy()


def _click_dialog_button(root, target: str, texts: list[str]) -> None:
    for widget in _walk_widgets(root):
        text = _widget_text(widget)
        if text:
            texts.append(str(text))
        if text == target and hasattr(widget, "invoke"):
            widget.invoke()
            return
    root.after(50, lambda: _click_dialog_button(root, target, texts))


def _walk_widgets(widget):
    for child in widget.winfo_children():
        yield child
        yield from _walk_widgets(child)


def _widget_text(widget) -> str:
    import tkinter as tk

    try:
        return str(widget.cget("text"))
    except tk.TclError:
        return ""


def _save_intake_workbook(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.append(["户名", "银行", "*交易类型", "*交易信息", "交易对方名称", "收入", "支出", "余额", "账号", "流水号", "日期"])
    ws.append(["张三", "工行", "A", "工资", "某公司", "100", "", "1000", "6001", "S1", "2024-01-01"])
    wb.save(path)

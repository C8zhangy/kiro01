"""测试 5.1-main-window：主窗口与分类打标面板（无头模式）。"""
from __future__ import annotations

import sys
import os

import pytest

# 无头环境跳过（CI 无 DISPLAY）
pytestmark = pytest.mark.skipif(
    sys.platform != "win32" and not os.environ.get("DISPLAY"),
    reason="需要图形环境",
)


def _make_root():
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    return root


# ── MainWindow ────────────────────────────────────────────────────────────────

def test_main_window_title():
    """窗口标题包含 app_name。"""
    import tkinter as tk
    from src.bootstrap.config_loader import load_config
    from src.ui.main_window import MainWindow

    root = _make_root()
    try:
        mw = MainWindow(root)
        cfg = load_config()
        assert cfg.app.app_name in root.title()
    finally:
        root.destroy()


def test_tabs_exist():
    """顶层 2 个 Tab 标签为"分类打标""样本入库"。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow

    root = _make_root()
    try:
        mw = MainWindow(root)
        tabs = [mw._notebook.tab(i, "text") for i in range(mw._notebook.index("end"))]
        assert "分类打标" in tabs
        assert "样本入库" in tabs
    finally:
        root.destroy()


def test_tab_switch_10_times():
    """Tab 切换 10 次无异常。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow

    root = _make_root()
    try:
        mw = MainWindow(root)
        for i in range(10):
            mw._notebook.select(i % 2)
            root.update()
    finally:
        root.destroy()


def test_set_file_progress_label():
    """set_file_progress(3, 5) 后 Label 显示"文件 3/5"。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow

    root = _make_root()
    try:
        mw = MainWindow(root)
        mw.set_file_progress(3, 5)
        assert mw._file_label.cget("text") == "文件 3/5"
        assert abs(mw._file_bar["value"] - 60.0) < 0.1
    finally:
        root.destroy()


def test_set_row_progress():
    """set_row_progress(66.7) 后下层进度条约 2/3。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow

    root = _make_root()
    try:
        mw = MainWindow(root)
        mw.set_row_progress(66.7)
        assert abs(mw._row_bar["value"] - 66.7) < 0.1
    finally:
        root.destroy()


def test_reset_progress():
    """reset_progress 后进度条归零。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow

    root = _make_root()
    try:
        mw = MainWindow(root)
        mw.set_file_progress(3, 5)
        mw.set_row_progress(50.0)
        mw.reset_progress()
        assert mw._file_bar["value"] == 0
        assert mw._row_bar["value"] == 0
    finally:
        root.destroy()


def test_append_log_100():
    """append_log 连续 100 条不卡顿，日志格式正确。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow

    root = _make_root()
    try:
        mw = MainWindow(root)
        for i in range(100):
            mw.append_log(f"[test.xlsx] - 第{i}行处理完成")
        content = mw._log_text.get("1.0", tk.END)
        assert "[test.xlsx]" in content
        # 格式检查：含时间戳括号
        assert "[20" in content
    finally:
        root.destroy()


def test_append_log_format():
    """日志格式符合 [YYYY-MM-DD HH:MM:SS] - 内容。"""
    import re
    import tkinter as tk
    from src.ui.main_window import MainWindow

    root = _make_root()
    try:
        mw = MainWindow(root)
        mw.append_log("[file.xlsx] - 处理完成")
        content = mw._log_text.get("1.0", tk.END)
        pattern = r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] - \[file\.xlsx\] - 处理完成"
        assert re.search(pattern, content), f"格式不符: {content!r}"
    finally:
        root.destroy()


# ── PanelClassify ─────────────────────────────────────────────────────────────

def test_panel_classify_buttons_exist():
    """分类打标面板包含：文件选择、开始打标、取消、打开结果文件按钮。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow
    from src.ui.panel_classify import PanelClassify

    root = _make_root()
    try:
        mw = MainWindow(root)
        panel = PanelClassify(mw.tab_classify, mw)
        # 检查按钮文本
        assert panel._btn_start.cget("text") == "开始打标"
        assert panel._btn_cancel.cget("text") == "取消"
        assert panel._btn_open.cget("text") == "打开结果文件"
    finally:
        root.destroy()


def test_open_result_initially_disabled():
    """打开结果文件按钮初始禁用。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow
    from src.ui.panel_classify import PanelClassify

    root = _make_root()
    try:
        mw = MainWindow(root)
        panel = PanelClassify(mw.tab_classify, mw)
        assert str(panel._btn_open.cget("state")) == "disabled"
    finally:
        root.destroy()


def test_on_cancel_resets_buttons():
    """on_cancel 后开始按钮恢复，取消按钮禁用。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow
    from src.ui.panel_classify import PanelClassify

    root = _make_root()
    try:
        mw = MainWindow(root)
        panel = PanelClassify(mw.tab_classify, mw)
        # 模拟运行中状态
        panel._btn_start.configure(state=tk.DISABLED)
        panel._btn_cancel.configure(state=tk.NORMAL)
        panel._running = True
        panel.on_cancel()
        assert str(panel._btn_start.cget("state")) == "normal"
        assert str(panel._btn_cancel.cget("state")) == "disabled"
        assert not panel._running
    finally:
        root.destroy()


def test_show_summary():
    """show_summary 显示正确格式的小结文本。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow
    from src.ui.panel_classify import PanelClassify, TaskSummary

    root = _make_root()
    try:
        mw = MainWindow(root)
        panel = PanelClassify(mw.tab_classify, mw)
        panel.show_summary(TaskSummary(total_rows=100, retrieval_hits=80, pending_review=5))
        text = panel._summary_var.get()
        assert "100 行" in text
        assert "检索命中 80" in text
        assert "待复核 5" in text
    finally:
        root.destroy()


def test_no_forbidden_text():
    """UI 文本不含"列映射""主体管理""案件管理"。"""
    import tkinter as tk
    from src.ui.main_window import MainWindow
    from src.ui.panel_classify import PanelClassify

    root = _make_root()
    try:
        mw = MainWindow(root)
        panel = PanelClassify(mw.tab_classify, mw)
        # 检查 Tab 标签
        tabs = [mw._notebook.tab(i, "text") for i in range(mw._notebook.index("end"))]
        for tab in tabs:
            assert "列映射" not in tab
            assert "主体管理" not in tab
            assert "案件管理" not in tab
    finally:
        root.destroy()

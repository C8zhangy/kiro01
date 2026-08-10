"""Conflict resolution dialog and thread-safe callback factory."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Callable

from src.core.conflict import ConflictInfo, Resolution
from src.logger import get_app_logger
from src.utils.timestamp import from_epoch

CONFLICT_TIMEOUT_S: float = 1800.0

_ApplyAllRef = list[Resolution | None]


class ConflictDialog:
    """冲突选择弹窗；只在 GUI 线程中创建和显示。"""

    WINDOW_TITLE: str = "文件冲突"
    WINDOW_SIZE: str = "420x320"

    def __init__(
        self,
        conflict: ConflictInfo,
        parent: tk.Tk,
        result_queue: "queue.Queue[Resolution]",
        apply_to_all_ref: _ApplyAllRef | None = None,
    ) -> None:
        """初始化冲突弹窗。

        Args:
            conflict: 冲突详情。
            parent: GUI 主窗口。
            result_queue: 用户选择结果队列。
            apply_to_all_ref: 可选共享缓存，用于“应用相同选择”。
        """
        self._conflict = conflict
        self._parent = parent
        self._result_queue = result_queue
        self._apply_to_all_ref = apply_to_all_ref
        self._apply_all_var = tk.BooleanVar(master=parent, value=False)
        self._window: tk.Toplevel | None = None
        self._resolved = False

    def show(self) -> None:
        """创建并显示弹窗；不调用 wait_window。"""
        self._window = tk.Toplevel(self._parent)
        self._window.title(self.WINDOW_TITLE)
        self._window.geometry(self.WINDOW_SIZE)
        self._window.resizable(False, False)
        self._window.protocol("WM_DELETE_WINDOW", self._on_skip)
        self._build_ui()

    def _build_ui(self) -> None:
        if self._window is None:
            return
        frame = ttk.Frame(self._window, padding=15)
        frame.pack(fill="both", expand=True)
        conflict = self._conflict
        ttk.Label(frame, text=f"文件：{conflict.rel_path}", font=("微软雅黑", 10, "bold")).pack(anchor="w")
        ttk.Separator(frame).pack(fill="x", pady=8)
        self._add_side_info(frame, "A", conflict.file_a, conflict.meta_a.size, conflict.meta_a.mtime)
        ttk.Label(frame, text="").pack()
        self._add_side_info(frame, "B", conflict.file_b, conflict.meta_b.size, conflict.meta_b.mtime)
        ttk.Label(frame, text=f"原因：{conflict.reason}").pack(anchor="w", pady=(8, 0))
        self._build_buttons(frame)
        ttk.Checkbutton(
            frame,
            text="对此次同步中的所有冲突应用相同选择",
            variable=self._apply_all_var,
        ).pack(anchor="w", pady=5)

    def _add_side_info(self, frame: ttk.Frame, side: str, path: Path, size: int, mtime: float) -> None:
        ttk.Label(frame, text=f"{side} 端：{path}").pack(anchor="w")
        ttk.Label(
            frame,
            text=f"  大小：{self._fmt(size)}    修改：{self._format_mtime(mtime)}",
        ).pack(anchor="w")

    def _build_buttons(self, frame: ttk.Frame) -> None:
        button_frame = ttk.Frame(frame)
        button_frame.pack(fill="x", pady=10)
        buttons = (
            ("保留 A", Resolution.KEEP_A),
            ("保留 B", Resolution.KEEP_B),
            ("都保留(改名)", Resolution.KEEP_BOTH),
        )
        for text, resolution in buttons:
            ttk.Button(button_frame, text=text, command=lambda r=resolution: self._on_choice(r)).pack(
                side="left", padx=5
            )

    def _on_choice(self, resolution: Resolution) -> None:
        if self._apply_all_var.get() and self._apply_to_all_ref is not None:
            self._apply_to_all_ref[0] = resolution
        self._finish(resolution)

    def _on_skip(self) -> None:
        self._finish(Resolution.SKIP)

    def _finish(self, resolution: Resolution) -> None:
        if self._resolved:
            return
        self._resolved = True
        self._result_queue.put(resolution)
        if self._window is not None:
            self._window.destroy()
            self._window = None

    @staticmethod
    def _fmt(size_bytes: int) -> str:
        if size_bytes < 1024:
            return f"{size_bytes} B"
        if size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        if size_bytes < 1024 * 1024 * 1024:
            return f"{size_bytes / (1024 * 1024):.1f} MB"
        return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"

    @staticmethod
    def _format_mtime(mtime: float) -> str:
        try:
            return from_epoch(mtime)
        except (ValueError, OSError):
            return "未知时间"


def make_conflict_callback(gui_root: tk.Tk) -> Callable[[ConflictInfo], Resolution]:
    """生成可从 worker 线程调用的线程安全冲突回调。"""
    log = get_app_logger(__name__)
    lock = threading.Lock()
    apply_to_all: _ApplyAllRef = [None]

    def show_in_gui(info: ConflictInfo, result_queue: "queue.Queue[Resolution]") -> None:
        dialog = ConflictDialog(info, gui_root, result_queue, apply_to_all)
        dialog.show()

    def reset_apply_to_all() -> None:
        apply_to_all[0] = None

    def callback(info: ConflictInfo) -> Resolution:
        cached = apply_to_all[0]
        if cached is not None:
            return cached
        with lock:
            cached = apply_to_all[0]
            if cached is not None:
                return cached
            result_queue: queue.Queue[Resolution] = queue.Queue(1)
            try:
                gui_root.after(0, show_in_gui, info, result_queue)
            except tk.TclError:
                log.warning("GUI 已关闭，冲突自动 SKIP: %s", info.rel_path)
                return Resolution.SKIP
            try:
                return result_queue.get(timeout=CONFLICT_TIMEOUT_S)
            except queue.Empty:
                log.warning("冲突弹窗超时（30 分钟），自动 SKIP: %s", info.rel_path)
                return Resolution.SKIP

    callback.reset_apply_to_all = reset_apply_to_all  # type: ignore[attr-defined]
    callback._apply_to_all_ref = apply_to_all  # type: ignore[attr-defined]
    return callback

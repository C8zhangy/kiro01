"""Initial sync strategy selection dialog."""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Optional

from src.core.comparator import FolderScanner
from src.core.filter import ExcludeFilter
from src.logger import get_app_logger

STRATEGY_A_TO_B: str = "a_to_b"
STRATEGY_B_TO_A: str = "b_to_a"
STRATEGY_UNION: str = "union"
CONFIRM_DELETE_THRESHOLD: int = 100


class InitialSyncDialog:
    """首次同步策略选择模态弹窗。"""

    WINDOW_TITLE: str = "首次同步策略"
    WINDOW_SIZE: str = "480x380"

    def __init__(
        self,
        folder_a: Path,
        folder_b: Path,
        parent: Optional[tk.Tk] = None,
    ) -> None:
        """初始化弹窗参数。

        Args:
            folder_a: A 文件夹绝对路径。
            folder_b: B 文件夹绝对路径。
            parent: 父窗口；None 时 show() 创建隐藏 Tk。
        """
        self.folder_a = Path(folder_a)
        self.folder_b = Path(folder_b)
        self._parent = parent
        self._owns_parent = False
        self._window: tk.Toplevel | None = None
        self._strategy_var: tk.StringVar | None = None
        self._lbl_a_info: ttk.Label | None = None
        self._lbl_b_info: ttk.Label | None = None
        self._lbl_status: ttk.Label | None = None
        self._btn_start: ttk.Button | None = None
        self._scan_thread: threading.Thread | None = None
        self._result: str | None = None
        self._a_count = 0
        self._b_count = 0
        self._log = get_app_logger(__name__)

    def show(self) -> Optional[str]:
        """弹出模态弹窗，阻塞直到用户操作并返回策略或 None。"""
        self._result = None
        if self._parent is None:
            self._parent = tk.Tk()
            self._parent.withdraw()
            self._owns_parent = True
        self._window = tk.Toplevel(self._parent)
        self._window.title(self.WINDOW_TITLE)
        self._window.geometry(self.WINDOW_SIZE)
        self._window.resizable(False, False)
        self._window.transient(self._parent)
        self._window.grab_set()
        self._window.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self._build_ui()
        self._start_prescan()
        try:
            self._parent.wait_window(self._window)
        finally:
            if self._owns_parent and self._parent is not None:
                self._parent.destroy()
                self._parent = None
                self._owns_parent = False
        return self._result

    def _build_ui(self) -> None:
        if self._window is None or self._parent is None:
            return
        frame = ttk.Frame(self._window, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="请选择首次同步策略").pack(anchor="w", pady=(0, 8))
        self._lbl_a_info = ttk.Label(frame, text=f"A: {self.folder_a}  (统计中)")
        self._lbl_b_info = ttk.Label(frame, text=f"B: {self.folder_b}  (统计中)")
        self._lbl_a_info.pack(anchor="w", pady=2)
        self._lbl_b_info.pack(anchor="w", pady=2)
        self._strategy_var = tk.StringVar(master=self._parent, value=STRATEGY_UNION)
        for value, text in self._strategy_options():
            ttk.Radiobutton(frame, text=text, variable=self._strategy_var, value=value).pack(
                anchor="w", padx=20, pady=4
            )
        self._lbl_status = ttk.Label(frame, text="")
        self._lbl_status.pack(anchor="w", pady=(8, 0))
        button_frame = ttk.Frame(frame)
        button_frame.pack(side="bottom", fill="x", pady=(12, 0))
        self._btn_start = ttk.Button(
            button_frame, text="开始同步", command=self._on_confirm, state="disabled"
        )
        self._btn_start.pack(side="right", padx=5)
        ttk.Button(button_frame, text="取消", command=self._on_cancel).pack(side="right")

    def _strategy_options(self) -> list[tuple[str, str]]:
        return [
            (STRATEGY_A_TO_B, "A → B    以 A 为准，B 变为 A 的镜像"),
            (STRATEGY_B_TO_A, "B → A    以 B 为准，A 变为 B 的镜像"),
            (STRATEGY_UNION, "A ∪ B    合集模式，互相补齐（推荐）"),
        ]

    def _start_prescan(self) -> None:
        if self._btn_start is not None:
            self._btn_start.config(state="disabled")
        if self._lbl_status is not None:
            self._lbl_status.config(text="正在统计文件...")
        self._scan_thread = threading.Thread(target=self._prescan_worker, daemon=True)
        self._scan_thread.start()

    def _prescan_worker(self) -> None:
        try:
            a_count, a_size = self._count_folder(self.folder_a)
            b_count, b_size = self._count_folder(self.folder_b)
            self._after(0, self._on_prescan_done, a_count, a_size, b_count, b_size)
        except Exception:
            self._log.exception("预扫描失败")
            self._after(0, self._on_prescan_error)

    def _count_folder(self, path: Path) -> tuple[int, int]:
        scanner = FolderScanner(path, ExcludeFilter([]))
        count = 0
        total_size = 0
        for meta in scanner.scan_iter():
            if not meta.is_dir:
                count += 1
                total_size += meta.size
        return count, total_size

    def _on_prescan_done(
        self,
        a_count: int,
        a_size: int,
        b_count: int,
        b_size: int,
    ) -> None:
        self._a_count = a_count
        self._b_count = b_count
        if self._lbl_a_info is not None:
            self._lbl_a_info.config(text=f"A: {self.folder_a}  ({a_count} 文件，{self._fmt_size(a_size)})")
        if self._lbl_b_info is not None:
            self._lbl_b_info.config(text=f"B: {self.folder_b}  ({b_count} 文件，{self._fmt_size(b_size)})")
        if self._lbl_status is not None:
            self._lbl_status.config(text="")
        if self._btn_start is not None:
            self._btn_start.config(state="normal")

    def _on_prescan_error(self) -> None:
        if self._lbl_status is not None:
            self._lbl_status.config(text="统计失败，仍可选择策略")
        if self._btn_start is not None:
            self._btn_start.config(state="normal")

    def _on_confirm(self) -> None:
        strategy = self._strategy_var.get() if self._strategy_var is not None else STRATEGY_UNION
        if strategy == STRATEGY_A_TO_B and not self._confirm_delete("B", self._b_count):
            return
        if strategy == STRATEGY_B_TO_A and not self._confirm_delete("A", self._a_count):
            return
        self._result = strategy
        self._destroy_window()

    def _on_cancel(self) -> None:
        self._result = None
        self._destroy_window()

    def _confirm_delete(self, side: str, count: int) -> bool:
        if count <= CONFIRM_DELETE_THRESHOLD:
            return True
        return messagebox.askyesno(
            "确认删除",
            f"{side} 端有 {count} 个文件将被删除（移入回收站），确定？",
            parent=self._window,
        )

    def _after(self, delay: int, callback, *args) -> None:
        if self._window is None:
            return
        try:
            self._window.after(delay, callback, *args)
        except tk.TclError:
            self._log.exception("预扫描结果回传失败")

    def _destroy_window(self) -> None:
        if self._window is not None:
            self._window.destroy()
            self._window = None

    @staticmethod
    def _fmt_size(size_bytes: int) -> str:
        if size_bytes < 1024:
            return f"{size_bytes} B"
        if size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        if size_bytes < 1024 * 1024 * 1024:
            return f"{size_bytes / (1024 * 1024):.1f} MB"
        return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"

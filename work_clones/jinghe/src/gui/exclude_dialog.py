"""Exclude rule editor dialog."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Optional

from src.config import Config
from src.logger import get_app_logger

PROTECTED_PATTERNS: list[str] = ["*.镜合tmp"]
DEFAULT_PATTERNS: list[str] = [
    "*.tmp",
    "*.swp",
    "~$*",
    "Thumbs.db",
    ".DS_Store",
    "desktop.ini",
    "*.镜合tmp",
]


class ExcludeRulesDialog:
    """排除规则编辑模态弹窗。"""

    WINDOW_TITLE: str = "排除规则"
    WINDOW_SIZE: str = "400x380"

    def __init__(self, config: Config, parent: Optional[tk.Tk] = None) -> None:
        """初始化弹窗状态。

        Args:
            config: 已 load 的 Config 实例。
            parent: 父窗口；show() 调用时由 TkHost 提供，此处保留兼容。
        """
        self.config = config
        self._owns_parent = False
        self._parent: tk.Tk | None = parent
        self._window: tk.Toplevel | None = None
        self._listbox: tk.Listbox | None = None
        self._patterns = self._initial_patterns()
        self._log = get_app_logger(__name__)

    def show(self) -> None:
        """弹出模态弹窗（非阻塞）。

        通过 TkHost 在 Tk 线程里创建 Toplevel，避免在非主线程创建
        tk.Tk() 导致的 Win32 DDE 死锁。
        """
        from src.gui.dialogs import _get_shared_tk_host

        host = _get_shared_tk_host()

        def _open_in_tk_thread() -> None:
            try:
                root = host._root
                if root is None:
                    self._log.error("TkHost root 未就绪，无法打开排除规则弹窗")
                    return
                self._owns_parent = False
                self._parent = root
                self._window = tk.Toplevel(root)
                self._window.title(self.WINDOW_TITLE)
                self._window.geometry(self.WINDOW_SIZE)
                self._window.resizable(False, False)
                # 注意：不调用 transient(root)。TkHost 的 root 是 withdrawn 隐藏窗口，
                # transient 关联到 withdrawn master 会导致 Toplevel 被 Tk/WM 强制保持
                # withdrawn，后续 deiconify/geometry 全部失效。grab_set 已提供模态语义。
                self._window.protocol("WM_DELETE_WINDOW", self._on_cancel)
                self._build_ui()
                self._safe_grab()
                self._bring_to_front()
            except Exception:
                self._log.exception("排除规则弹窗打开异常")

        host.schedule(_open_in_tk_thread)

    def _initial_patterns(self) -> list[str]:
        raw = self.config.get("exclude.patterns", [])
        patterns = [str(pattern) for pattern in raw] if isinstance(raw, list) else []
        return self._with_protected(patterns)

    def _build_ui(self) -> None:
        if self._window is None:
            return
        frame = ttk.Frame(self._window, padding=10)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="当前规则（glob 模式）：").pack(anchor="w")
        self._build_listbox(frame)
        self._build_edit_buttons(frame)
        ttk.Label(
            frame,
            text="提示：以 / 结尾匹配目录，如 node_modules/",
            foreground="gray",
        ).pack(anchor="w", pady=3)
        self._build_action_buttons(frame)

    def _safe_grab(self) -> None:
        if self._window is None:
            return
        try:
            self._window.grab_set()
        except tk.TclError as exc:
            self._log.warning("排除规则弹窗无法 grab，降级为普通窗口: %s", exc)

    def _bring_to_front(self) -> None:
        if self._window is None:
            return
        attributes = getattr(self._window, "attributes", None)
        if attributes is not None:
            try:
                attributes("-topmost", True)
                after = getattr(self._window, "after", None)
                if after is not None:
                    after(200, lambda: attributes("-topmost", False))
            except tk.TclError:
                self._log.debug("排除规则弹窗 topmost 置前失败")
        for method_name in ("deiconify", "lift", "focus_force"):
            method = getattr(self._window, method_name, None)
            if method is None:
                continue
            try:
                method()
            except tk.TclError:
                self._log.debug("排除规则弹窗置前失败: %s", method_name)

    def _build_listbox(self, frame: ttk.Frame) -> None:
        list_frame = ttk.Frame(frame)
        list_frame.pack(fill="both", expand=True, pady=5)
        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side="right", fill="y")
        self._listbox = tk.Listbox(
            list_frame,
            selectmode=tk.SINGLE,
            yscrollcommand=scrollbar.set,
            height=10,
        )
        self._listbox.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self._listbox.yview)
        self._refresh_listbox()

    def _build_edit_buttons(self, frame: ttk.Frame) -> None:
        button_frame = ttk.Frame(frame)
        button_frame.pack(fill="x", pady=5)
        buttons = (
            ("+ 添加", self._on_add),
            ("- 删除", self._on_delete),
            ("↺ 恢复默认", self._on_reset),
        )
        for text, command in buttons:
            ttk.Button(button_frame, text=text, command=command).pack(side="left", padx=3)

    def _build_action_buttons(self, frame: ttk.Frame) -> None:
        action_frame = ttk.Frame(frame)
        action_frame.pack(fill="x")
        ttk.Button(action_frame, text="确定", command=self._on_confirm).pack(side="right", padx=5)
        ttk.Button(action_frame, text="取消", command=self._on_cancel).pack(side="right")

    def _refresh_listbox(self) -> None:
        if self._listbox is None:
            return
        self._listbox.delete(0, tk.END)
        for pattern in self._patterns:
            self._listbox.insert(tk.END, pattern)

    def _on_add(self) -> None:
        pattern = simpledialog.askstring(
            "添加排除规则",
            "输入 glob 模式（如 *.log、node_modules/）：",
            parent=self._window,
        )
        if pattern is None:
            return
        normalized = pattern.strip()
        warning = self._validate_new_pattern(normalized)
        if warning is not None:
            messagebox.showwarning(warning[0], warning[1], parent=self._window)
            return
        self._patterns.append(normalized)
        if self._listbox is not None:
            self._listbox.insert(tk.END, normalized)

    def _on_delete(self) -> None:
        if self._listbox is None:
            return
        selection = self._listbox.curselection()
        if not selection:
            return
        index = int(selection[0])
        pattern = self._patterns[index]
        if pattern in PROTECTED_PATTERNS:
            messagebox.showwarning(
                "不可删除",
                f"规则 '{pattern}' 是系统保护项，不能删除",
                parent=self._window,
            )
            return
        self._patterns.pop(index)
        self._listbox.delete(index)

    def _on_reset(self) -> None:
        if not messagebox.askyesno(
            "恢复默认",
            "确定恢复为默认规则？当前自定义规则将丢失。",
            parent=self._window,
        ):
            return
        self._patterns = list(DEFAULT_PATTERNS)
        self._refresh_listbox()

    def _on_confirm(self) -> None:
        self._patterns = self._with_protected(self._patterns)
        self.config.set("exclude.patterns", list(self._patterns))
        self._log.info("排除规则已更新：%d 条", len(self._patterns))
        self._destroy_window()

    def _on_cancel(self) -> None:
        self._destroy_window()

    def _validate_new_pattern(self, pattern: str) -> tuple[str, str] | None:
        if not pattern:
            return "无效", "规则不能为空"
        if "\x00" in pattern:
            return "无效", "规则不能包含空字符"
        if pattern.lower() in {existing.lower() for existing in self._patterns}:
            return "重复", f"规则 '{pattern}' 已存在"
        return None

    def _with_protected(self, patterns: list[str]) -> list[str]:
        result = list(patterns)
        existing = {pattern.lower() for pattern in result}
        for protected in PROTECTED_PATTERNS:
            if protected.lower() not in existing:
                result.append(protected)
        return result

    def _destroy_window(self) -> None:
        if self._window is not None:
            self._window.destroy()
            self._window = None

"""Tkinter dialogs used by the desktop GUI."""
from __future__ import annotations

import threading
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from src.gui.conflict_dialog import CONFLICT_TIMEOUT_S, ConflictDialog, make_conflict_callback
from src.gui.dialog_threads import bring_window_to_front, set_temporarily_topmost
from src.gui.exclude_dialog import DEFAULT_PATTERNS, PROTECTED_PATTERNS, ExcludeRulesDialog
from src.gui.initial_sync_dialog import CONFIRM_DELETE_THRESHOLD, InitialSyncDialog, STRATEGY_A_TO_B, STRATEGY_B_TO_A, STRATEGY_UNION
from src.logger import get_app_logger
from src.manager import SYNC_MODE_AUTO, SYNC_MODE_DISABLED, SYNC_MODE_MANUAL, SyncManager, SyncPair

@dataclass
class _DialogPair:
    row_id: str
    original_id: str | None
    folder_a: Path
    folder_b: Path
    enabled: bool
    sync_mode: str = "auto"


class FolderPairDialog:
    """文件夹对管理模态弹窗。

    用法：
        dialog = FolderPairDialog(manager, parent=root_or_none)
        dialog.show()
    """

    WINDOW_TITLE: str = "管理同步文件夹对"
    WINDOW_SIZE: str = "720x400"

    def __init__(self, manager: SyncManager, parent: Optional[tk.Tk] = None) -> None:
        """初始化弹窗并读取当前同步文件夹对。

        Args:
            manager: SyncManager 实例（可为测试 mock）。
            parent: 父窗口；show() 调用时由 TkHost 提供，此处保留兼容。
        """
        self.manager = manager
        self._owns_parent = False
        self._parent: tk.Tk | None = parent
        self._window: tk.Toplevel | None = None
        self._tree: ttk.Treeview | None = None
        self._log = get_app_logger(__name__)
        self._rows: dict[str, _DialogPair] = {}
        self._pending_add: list[tuple[Path, Path]] = []
        self._pending_remove: list[str] = []
        self._pending_edit: dict[str, tuple[Path, Path]] = {}
        self._new_index = 0
        self._on_close_callback: "Callable[[], None] | None" = None
        self._load_pairs(manager.get_pairs())

    def show(self, on_close: "Callable[[], None] | None" = None) -> None:
        """弹出模态弹窗（非阻塞）。

        通过 TkHost 在 Tk 线程里创建 Toplevel，避免在非主线程创建
        tk.Tk() 导致的 Win32 DDE 死锁。
        弹窗关闭后调用 on_close 回调。

        Args:
            on_close: 弹窗关闭后的回调，由调用方负责线程安全投递。
        """
        host = _get_shared_tk_host()

        def _open_in_tk_thread() -> None:
            try:
                root = host._root
                if root is None:
                    self._log.error("TkHost root 未就绪，无法打开文件夹对管理弹窗")
                    return
                self._owns_parent = False
                self._parent = root
                self._on_close_callback = on_close  # 存储供 _on_confirm 使用
                self._window = tk.Toplevel(root)
                self._window.title(self.WINDOW_TITLE)
                self._window.geometry(self.WINDOW_SIZE)
                self._window.resizable(False, False)
                # 注意：不调用 transient(root)。TkHost 的 root 是 withdrawn 隐藏窗口，
                # transient 关联到 withdrawn master 会导致 Toplevel 被 Tk/WM 强制保持
                # withdrawn，后续 deiconify/geometry 全部失效。grab_set 已提供模态语义。
                self._window.protocol(
                    "WM_DELETE_WINDOW", lambda: self._close_and_notify(on_close)
                )
                self._build_ui()
                self._safe_grab()
                self._bring_to_front()
            except Exception:
                self._log.exception("文件夹对管理弹窗打开异常")
                if on_close is not None:
                    try:
                        on_close()
                    except Exception:
                        self._log.exception("文件夹对管理弹窗 on_close 兜底回调异常")

        host.schedule(_open_in_tk_thread)

    def _close_and_notify(self, on_close: "Callable[[], None] | None") -> None:
        """关闭弹窗并触发 on_close 回调。"""
        self._on_cancel()
        if on_close is not None:
            try:
                on_close()
            except Exception:
                self._log.exception("文件夹对管理弹窗 on_close 回调异常")

    @staticmethod
    def validate_pair(folder_a: Path, folder_b: Path) -> Optional[str]:
        """校验文件夹对合法性。

        Args:
            folder_a: 文件夹 A 的路径。
            folder_b: 文件夹 B 的路径。

        Returns:
            None 表示通过；否则返回错误信息。
        """
        a_path = folder_a.resolve()
        b_path = folder_b.resolve()
        if a_path == b_path:
            return "A 和 B 不能是同一文件夹"
        if _is_child(a_path, b_path):
            return "A 不能是 B 的子目录"
        if _is_child(b_path, a_path):
            return "B 不能是 A 的子目录"
        if not a_path.is_dir():
            return f"A 路径不存在或不是目录：{a_path}"
        if not b_path.is_dir():
            return f"B 路径不存在或不是目录：{b_path}"
        return None

    def _load_pairs(self, pairs: list[SyncPair]) -> None:
        for pair in pairs:
            self._rows[pair.id] = _DialogPair(
                row_id=pair.id,
                original_id=pair.id,
                folder_a=Path(pair.folder_a).resolve(),
                folder_b=Path(pair.folder_b).resolve(),
                enabled=pair.enabled,
                sync_mode=pair.sync_mode,
            )

    def _build_ui(self) -> None:
        if self._window is None:
            return
        frame = ttk.Frame(self._window, padding=10)
        frame.pack(fill="both", expand=True)

        # 中间区域：左边 Treeview，右边操作按钮（新增/编辑/删除）
        middle = ttk.Frame(frame)
        middle.pack(fill="both", expand=True)
        self._build_tree(middle)
        ops = ttk.Frame(middle)
        ops.pack(side="right", fill="y", padx=(10, 0))
        for text, command in (
            ("新增", self._on_add),
            ("编辑", self._on_edit),
            ("删除", self._on_delete),
        ):
            ttk.Button(ops, text=text, width=8, command=command).pack(pady=3)

        # 底栏：取消（左）+ 确定（右）
        bottom = ttk.Frame(frame)
        bottom.pack(fill="x", pady=(10, 0))
        ttk.Button(bottom, text="取消", width=10, command=self._on_cancel).pack(
            side="left", padx=5
        )
        ttk.Button(bottom, text="确定", width=10, command=self._on_confirm).pack(
            side="right", padx=5
        )

    def _safe_grab(self) -> None:
        if self._window is None:
            return
        try:
            self._window.grab_set()
        except tk.TclError as exc:
            self._log.warning("文件夹对管理弹窗无法 grab，降级为普通窗口: %s", exc)
            set_temporarily_topmost(self._window, self._log, "folder pair dialog")

    def _bring_to_front(self) -> None:
        if self._window is None:
            return
        bring_window_to_front(self._window, self._log, "folder pair dialog")

    def _build_tree(self, frame: ttk.Frame) -> None:
        columns = ("sync_mode", "action", "folder_a", "folder_b")
        self._tree = ttk.Treeview(frame, columns=columns, show="headings", height=9)
        self._tree.heading("sync_mode", text="同步模式")
        self._tree.heading("action", text="操作")
        self._tree.heading("folder_a", text="文件夹 A")
        self._tree.heading("folder_b", text="文件夹 B")
        self._tree.column("sync_mode", width=80, anchor="center")
        self._tree.column("action", width=60, anchor="center")
        self._tree.column("folder_a", width=200)
        self._tree.column("folder_b", width=200)
        self._tree.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self._tree.yview)
        scrollbar.pack(side="right", fill="y")
        self._tree.configure(yscrollcommand=scrollbar.set)
        self._tree.bind("<ButtonRelease-1>", self._on_tree_click)
        self._tree.bind("<Motion>", self._on_tree_motion)
        self._tree.bind("<Leave>", self._on_tree_leave)
        # tooltip 相关
        self._tooltip: tk.Toplevel | None = None
        for row in self._rows.values():
            self._insert_tree_row(row)
        self._update_row_tags()

    def _insert_tree_row(self, row: _DialogPair) -> None:
        if self._tree is None:
            return
        self._tree.insert("", "end", iid=row.row_id, values=self._row_values(row))

    def _row_values(self, row: _DialogPair) -> tuple[str, str, str, str]:
        mode_labels = {
            SYNC_MODE_AUTO: "🟢 自动",
            SYNC_MODE_MANUAL: "🟡 手动",
            SYNC_MODE_DISABLED: "⚫ 停用",
        }
        mode_text = mode_labels.get(row.sync_mode, "🟡 手动")
        if row.sync_mode == SYNC_MODE_MANUAL:
            action_text = "⏸ 暂停" if row.enabled else "▶ 开始"
        else:
            action_text = ""
        return mode_text, action_text, str(row.folder_a), str(row.folder_b)

    def _on_tree_click(self, event: tk.Event) -> None:
        """处理单击事件：模式列循环切换，操作列手动启动。"""
        row_id = self._tree.identify_row(event.y) if self._tree else ""
        if not row_id:
            return
        col = self._tree.identify_column(event.x) if self._tree else ""
        row = self._rows.get(row_id)
        if row is None:
            return

        if col == "#1":  # 同步模式列 — 循环切换
            modes = [SYNC_MODE_AUTO, SYNC_MODE_MANUAL, SYNC_MODE_DISABLED]
            idx = modes.index(row.sync_mode) if row.sync_mode in modes else 0
            row.sync_mode = modes[(idx + 1) % len(modes)]
            # 同步模式改变时立即持久化
            if row.original_id:
                try:
                    self.manager.set_sync_mode(row.original_id, row.sync_mode)
                except (KeyError, ValueError):
                    pass
            self._refresh_row(row_id, row)
        elif col == "#2":  # 操作列 — 手动启动/暂停
            if row.sync_mode == SYNC_MODE_MANUAL:
                if not row.enabled:
                    # 启动
                    row.enabled = True
                    if row.original_id:
                        try:
                            self.manager.start_pair(row.original_id)
                            self._log.info("手动启动同步对: %s", row.original_id)
                        except (KeyError, Exception):
                            self._log.exception("手动启动同步对失败: %s", row.original_id)
                            row.enabled = False
                else:
                    # 暂停
                    row.enabled = False
                    if row.original_id:
                        try:
                            self.manager.stop_pair(row.original_id)
                            self._log.info("手动暂停同步对: %s", row.original_id)
                        except (KeyError, Exception):
                            self._log.exception("手动暂停同步对失败: %s", row.original_id)
                            row.enabled = True
                self._refresh_row(row_id, row)

    def _refresh_row(self, row_id: str, row: _DialogPair) -> None:
        """刷新行显示并更新 tag。"""
        if self._tree is None:
            return
        self._tree.item(row_id, values=self._row_values(row))
        self._update_single_row_tag(row_id, row)

    def _update_row_tags(self) -> None:
        """根据模式设置行 tag（停用行灰色显示）。"""
        if self._tree is None:
            return
        try:
            self._tree.tag_configure("disabled", foreground="gray")
            self._tree.tag_configure("normal", foreground="")
        except (tk.TclError, AttributeError):
            return
        for row_id, row in self._rows.items():
            self._update_single_row_tag(row_id, row)

    def _update_single_row_tag(self, row_id: str, row: _DialogPair) -> None:
        if self._tree is None:
            return
        tag = "disabled" if row.sync_mode == SYNC_MODE_DISABLED else "normal"
        try:
            self._tree.item(row_id, tags=(tag,))
        except (tk.TclError, AttributeError, TypeError):
            pass

    def _on_tree_motion(self, event: tk.Event) -> None:
        """鼠标移动时，悬停在路径列显示 tooltip。"""
        if self._tree is None:
            return
        row_id = self._tree.identify_row(event.y)
        col = self._tree.identify_column(event.x)
        if not row_id or col not in ("#3", "#4"):
            self._hide_tooltip()
            return
        row = self._rows.get(row_id)
        if row is None:
            self._hide_tooltip()
            return
        text = str(row.folder_a) if col == "#3" else str(row.folder_b)
        self._show_tooltip(event, text)

    def _on_tree_leave(self, event: tk.Event) -> None:
        self._hide_tooltip()

    def _show_tooltip(self, event: tk.Event, text: str) -> None:
        """在鼠标位置附近显示路径提示框。"""
        if self._window is None:
            return
        self._hide_tooltip()
        tip = tk.Toplevel(self._window)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{event.x_root + 10}+{event.y_root + 10}")
        label = tk.Label(
            tip, text=text, background="#ffffe0", relief="solid",
            borderwidth=1, font=("TkDefaultFont", 9),
        )
        label.pack()
        self._tooltip = tip

    def _hide_tooltip(self) -> None:
        if self._tooltip is not None:
            self._tooltip.destroy()
            self._tooltip = None

    def _on_add(self) -> None:
        picked = self._pick_pair("选择文件夹 A", "选择文件夹 B")
        if picked is None:
            return
        row_id = self._next_row_id()
        row = _DialogPair(row_id, None, picked[0], picked[1], False, SYNC_MODE_MANUAL)
        self._rows[row_id] = row
        self._pending_add.append(picked)
        self._insert_tree_row(row)
        self._update_single_row_tag(row_id, row)

    def _on_edit(self) -> None:
        row_id = self._selected_row_id()
        if not row_id:
            return
        row = self._rows[row_id]
        picked = self._pick_pair("重新选择文件夹 A", "重新选择文件夹 B", row)
        if picked is None:
            return
        self._replace_pending_pair(row, picked)
        row.folder_a, row.folder_b = picked
        if self._tree is not None:
            self._tree.item(row_id, values=self._row_values(row))

    def _on_delete(self) -> None:
        row_id = self._selected_row_id()
        if not row_id or self._window is None:
            return
        if not messagebox.askyesno("确认删除", "确定删除选中的文件夹对？", parent=self._window):
            return
        row = self._rows.pop(row_id)
        self._remove_pending_pair(row)
        if row.original_id and row.original_id not in self._pending_remove:
            self._pending_remove.append(row.original_id)
        if self._tree is not None:
            self._tree.delete(row_id)

    def _on_confirm(self) -> None:
        for pair_id in self._pending_remove:
            try:
                self.manager.remove_pair(pair_id)
                self._log.info("已删除 pair: %s", pair_id)
            except Exception:
                self._log.exception("删除 pair %s 失败", pair_id)
        for folder_a, folder_b in self._pending_add:
            # 查找对应行获取 sync_mode
            mode = SYNC_MODE_MANUAL
            for row in self._rows.values():
                if row.folder_a == folder_a and row.folder_b == folder_b:
                    mode = row.sync_mode
                    break
            try:
                new_id = self.manager.add_pair(folder_a, folder_b, sync_mode=mode)
                self._log.info("已新增 pair: %s (%s ↔ %s) mode=%s", new_id, folder_a, folder_b, mode)
            except ValueError as exc:
                messagebox.showerror("新增失败", str(exc), parent=self._window)
                return
            except Exception:
                self._log.exception("新增 pair 失败 (%s ↔ %s)", folder_a, folder_b)
        self._close_and_notify(self._on_close_callback)

    def _on_cancel(self) -> None:
        self._pending_add.clear()
        self._pending_remove.clear()
        self._pending_edit.clear()
        self._destroy_window()

    def _pick_pair(
        self,
        title_a: str,
        title_b: str,
        current: _DialogPair | None = None,
    ) -> tuple[Path, Path] | None:
        folder_a = self._ask_directory(title_a, current.folder_a if current else None)
        if not folder_a:
            return None
        folder_b = self._ask_directory(title_b, current.folder_b if current else None)
        if not folder_b:
            return None
        picked = (Path(folder_a).resolve(), Path(folder_b).resolve())
        error = self.validate_pair(picked[0], picked[1])
        if error:
            messagebox.showerror("校验失败", error, parent=self._window)
            return None
        return picked

    def _ask_directory(self, title: str, initial: Path | None) -> str:
        kwargs = {"title": title, "parent": self._window}
        if initial is not None:
            kwargs["initialdir"] = str(initial)
        return filedialog.askdirectory(**kwargs)

    def _replace_pending_pair(self, row: _DialogPair, picked: tuple[Path, Path]) -> None:
        self._remove_pending_pair(row)
        if row.original_id is None:
            self._pending_add.append(picked)
            return
        if row.original_id not in self._pending_remove:
            self._pending_remove.append(row.original_id)
        self._pending_edit[row.original_id] = picked
        self._pending_add.append(picked)

    def _remove_pending_pair(self, row: _DialogPair) -> None:
        current = (row.folder_a, row.folder_b)
        if current in self._pending_add:
            self._pending_add.remove(current)
        if row.original_id is not None:
            self._pending_edit.pop(row.original_id, None)

    def _selected_row_id(self) -> str | None:
        if self._tree is None:
            return None
        selection = self._tree.selection()
        if selection:
            return str(selection[0])
        focused = self._tree.focus()
        return str(focused) if focused else None

    def _next_row_id(self) -> str:
        self._new_index += 1
        return f"new-{self._new_index}"

    def _destroy_window(self) -> None:
        if self._window is not None:
            self._window.destroy()
            self._window = None


def _is_child(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


# 模块级共享 TkHost 实例（延迟初始化）
_shared_tk_host: "object | None" = None
_shared_tk_host_lock = threading.Lock()


def _get_shared_tk_host() -> "object":
    """获取（或创建）模块级共享 TkHost 实例。"""
    global _shared_tk_host
    if _shared_tk_host is None:
        with _shared_tk_host_lock:
            if _shared_tk_host is None:
                from src.gui.tk_host import TkHost
                _shared_tk_host = TkHost()
    return _shared_tk_host


def _shutdown_shared_tk_host() -> None:
    """停止并清除共享 TkHost 实例。由 TrayApp.stop() 调用。"""
    global _shared_tk_host
    with _shared_tk_host_lock:
        host = _shared_tk_host
        _shared_tk_host = None
    if host is not None:
        try:
            host.stop()
        except Exception:
            get_app_logger(__name__).exception(
                "TkHost shutdown 异常（root 清理可能失败，须排查 TkHost.stop 路径）"
            )

"""Windows popup menu support for the tray icon."""

from __future__ import annotations

import ctypes
import itertools
from dataclasses import dataclass, field, fields
from typing import Callable, Optional

import win32con
import win32gui

from src.logger import get_app_logger


@dataclass
class MenuItem:
    """菜单项。

    Attributes:
        label: 菜单文本。
        callback: 点击回调；submenu 或 separator 时为 None。
        enabled: False 时显示为灰色不可点。
        checked: True 时菜单项前显示选中标记。
        radio: True 时表示单选项；checked 控制显示状态。
        submenu: 子菜单项列表；非 None 时本项展开为子菜单。
        separator: True 时本项为分隔线。
    """

    label: str = ""
    callback: Optional[Callable[[], None]] = None
    enabled: bool = True
    checked: bool = False
    radio: bool = False
    submenu: Optional[list["MenuItem"]] = field(default_factory=lambda: None)
    separator: bool = False


class TrayMenu:
    """托盘右键菜单。"""

    MENU_ID_BASE: int = 1000

    def __init__(self, items: list[MenuItem]) -> None:
        """初始化菜单。

        Args:
            items: 顶层菜单项列表。

        Raises:
            ValueError: items 为空。
        """
        if not items:
            raise ValueError("菜单项不能为空")
        self.items = items
        self._log = get_app_logger(__name__)
        self._id_counter = itertools.count(self.MENU_ID_BASE)
        self._items_by_id: dict[int, MenuItem] = {}

    def show(
        self,
        hwnd: int,
        x: int,
        y: int,
        *,
        execute_callback: bool = True,
    ) -> Callable[[], None] | None:
        """在屏幕坐标 (x, y) 弹出菜单。

        Args:
            hwnd: 父窗口句柄。
            x: 屏幕 X 坐标。
            y: 屏幕 Y 坐标。
            execute_callback: True 时立即执行菜单回调；False 时返回回调。

        Raises:
            OSError: Win32 API 失败。
        """
        self._reset_show_state()
        hmenu = win32gui.CreatePopupMenu()
        if not hmenu:
            raise OSError("CreatePopupMenu 失败")
        cmd = 0
        try:
            self._build_menu(hmenu, self.items)
            # AllowSetForegroundWindow 解锁前台权限（Windows 10/11 限制）
            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
            win32gui.SetForegroundWindow(hwnd)
            cmd = win32gui.TrackPopupMenu(
                hmenu,
                win32con.TPM_RIGHTBUTTON | win32con.TPM_RETURNCMD,
                x,
                y,
                0,
                hwnd,
                None,
            )
            win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)
        finally:
            self._destroy_menus(hmenu)
        if execute_callback:
            self._run_command(cmd)
            return None
        return self._callback_for_command(cmd)

    def update_item(self, label: str, /, **fields_to_update: object) -> None:
        """按 label 找到第一个菜单项并更新字段。

        Args:
            label: 要查找的菜单项文本。
            **fields_to_update: 要更新的字段和值。

        Raises:
            KeyError: label 未找到。
            ValueError: 字段名不存在。
        """
        self._validate_update_fields(fields_to_update)
        item = self._find_item(label, self.items)
        if item is None:
            raise KeyError(label)
        for name, value in fields_to_update.items():
            setattr(item, name, value)

    def _reset_show_state(self) -> None:
        self._id_counter = itertools.count(self.MENU_ID_BASE)
        self._items_by_id = {}

    def _build_menu(self, hmenu: int, items: list[MenuItem]) -> None:
        for item in items:
            if item.separator:
                win32gui.AppendMenu(hmenu, win32con.MF_SEPARATOR, 0, "")
            elif item.submenu is not None:
                self._append_submenu(hmenu, item)
            else:
                self._append_menu_item(hmenu, item)

    def _append_submenu(self, hmenu: int, item: MenuItem) -> None:
        sub_hmenu = win32gui.CreatePopupMenu()
        if not sub_hmenu:
            raise OSError("CreatePopupMenu 子菜单失败")
        self._build_menu(sub_hmenu, item.submenu or [])
        flags = win32con.MF_POPUP
        if not item.enabled:
            flags |= win32con.MF_GRAYED
        win32gui.AppendMenu(hmenu, flags, sub_hmenu, item.label)

    def _append_menu_item(self, hmenu: int, item: MenuItem) -> None:
        flags = win32con.MF_STRING
        if not item.enabled:
            flags |= win32con.MF_GRAYED
        if item.checked:
            flags |= win32con.MF_CHECKED
        cmd_id = next(self._id_counter)
        self._items_by_id[cmd_id] = item
        win32gui.AppendMenu(hmenu, flags, cmd_id, item.label)

    def _run_command(self, cmd: int) -> None:
        callback = self._callback_for_command(cmd)
        if callback is not None:
            self._safe_call(callback)

    def _callback_for_command(self, cmd: int) -> Callable[[], None] | None:
        if cmd <= 0:
            return None
        item = self._items_by_id.get(cmd)
        if item is None:
            return None
        return item.callback

    def _destroy_menus(self, hmenu: int) -> None:
        try:
            win32gui.DestroyMenu(hmenu)
        except Exception:
            self._log.exception("销毁菜单失败")

    def _safe_call(self, callback: Callable[[], None]) -> None:
        try:
            callback()
        except Exception:
            self._log.exception("菜单回调异常")

    def _find_item(self, label: str, items: list[MenuItem]) -> MenuItem | None:
        for item in items:
            if item.label == label:
                return item
            if item.submenu is not None:
                found = self._find_item(label, item.submenu)
                if found is not None:
                    return found
        return None

    @staticmethod
    def _validate_update_fields(fields_to_update: dict[str, object]) -> None:
        valid_fields = {item.name for item in fields(MenuItem)}
        for name in fields_to_update:
            if name not in valid_fields:
                raise ValueError(f"未知菜单字段: {name}")

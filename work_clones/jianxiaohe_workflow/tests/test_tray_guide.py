"""测试 5.3-tray-guide：系统托盘与首次启动引导。"""
from __future__ import annotations

import importlib
import os
import sqlite3
import sys
import threading
import types
from typing import Callable

import pytest


class _FakeIcon:
    def __init__(self, name: str, icon=None, title: str = "", menu=None) -> None:
        self.name = name
        self.icon = icon
        self.title = title
        self.menu = menu
        self.running = False
        self.visible = False
        self.stopped = False

    def run_detached(self, setup=None) -> None:
        self.running = True
        if setup is None:
            self.visible = True
            return
        setup(self)

    def stop(self) -> None:
        self.running = False
        self.visible = False
        self.stopped = True


class _FakeMenu:
    def __init__(self, *items) -> None:
        self._items = list(items)

    def __iter__(self):
        return iter(self._items)


class _FakeMenuItem:
    def __init__(self, text, action, default: bool = False) -> None:
        self.text = text
        self.action = action
        self.default = default

    def __call__(self, icon):
        return self.action(icon, self)


class _FakeRoot:
    def __init__(self) -> None:
        self.scheduled: list[tuple[int, Callable[[], None]]] = []

    def after(self, delay: int, callback: Callable[[], None]) -> str:
        self.scheduled.append((delay, callback))
        return "after-id"


def test_tray_icon_start_stop_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    """TrayIcon 初始化后 start/stop 生命周期正常。"""
    module = _patch_fake_icon(monkeypatch)
    tray = module.TrayIcon(lambda: None, lambda: None)

    tray.start()
    assert tray._icon.running
    assert tray._icon.visible

    tray.stop()
    assert tray._icon.stopped
    assert not tray._icon.visible


def test_tray_icon_state_image_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    """set_state 在 Idle/Running 间切换时更新图标对象。"""
    module = _patch_fake_icon(monkeypatch)
    tray = module.TrayIcon(lambda: None, lambda: None)
    idle_image = tray._icon.icon

    tray.set_state(module.TrayState.RUNNING)
    running_image = tray._icon.icon

    assert running_image is not idle_image
    assert _center_is_green(idle_image)
    assert _center_is_orange(running_image)


def test_tray_menu_labels_and_callbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    """托盘菜单为全中文，并触发 on_show/on_quit 回调。"""
    module = _patch_fake_icon(monkeypatch)
    calls: list[str] = []
    tray = module.TrayIcon(lambda: calls.append("show"), lambda: calls.append("quit"))

    items = list(tray._icon.menu)
    assert [item.text for item in items] == ["显示主窗口", "退出"]

    items[0](tray._icon)
    items[1](tray._icon)
    assert calls == ["show", "quit"]


def test_tray_callback_dispatches_to_tk_root(monkeypatch: pytest.MonkeyPatch) -> None:
    """托盘回调从后台线程触发时通过 Tk after 回到主线程。"""
    module = _patch_fake_icon(monkeypatch)
    root = _FakeRoot()
    calls: list[str] = []

    class Owner:
        def __init__(self) -> None:
            self._root = root

        def show(self) -> None:
            calls.append("show")

    tray = module.TrayIcon(Owner().show, lambda: None)
    item = list(tray._icon.menu)[0]
    thread = threading.Thread(target=lambda: item(tray._icon))
    thread.start()
    thread.join(timeout=3)

    assert calls == []
    assert root.scheduled and root.scheduled[0][0] == 0
    root.scheduled[0][1]()
    assert calls == ["show"]


def test_create_icon_image_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    """动态图标为 16x16 RGBA，Idle 绿点、Running 橙点。"""
    module = _patch_fake_icon(monkeypatch)

    idle = module._create_icon_image(module.TrayState.IDLE)
    running = module._create_icon_image(module.TrayState.RUNNING)

    assert idle.size == (16, 16)
    assert idle.mode == "RGBA"
    assert _center_is_green(idle)
    assert _center_is_orange(running)


def test_first_run_check_and_mark() -> None:
    """首次启动标记写入后，后续 check_first_run 返回 False。"""
    from src.ui.first_run_guide import check_first_run, mark_first_run_done

    conn = _make_meta_conn()
    try:
        assert check_first_run(conn)
        mark_first_run_done(conn)
        assert not check_first_run(conn)
        row = conn.execute("SELECT value FROM app_meta WHERE key='first_run_done'").fetchone()
        assert row == ("1",)
    finally:
        conn.close()


@pytest.mark.skipif(
    sys.platform != "win32" and not os.environ.get("DISPLAY"),
    reason="需要图形环境",
)
def test_show_guide_dialog_modal_closes() -> None:
    """首次启动引导弹窗可通过确认按钮关闭。"""
    import tkinter as tk
    from src.ui.first_run_guide import check_first_run, show_guide_dialog

    conn = _make_meta_conn()
    root = _make_root()
    try:
        root.after(50, lambda: _click_button(root, "我知道了"))
        show_guide_dialog(root, conn)
        assert not check_first_run(conn)
    finally:
        conn.close()
        root.destroy()


def _patch_fake_icon(monkeypatch: pytest.MonkeyPatch):
    fake_pystray = types.ModuleType("pystray")
    fake_pystray.Icon = _FakeIcon
    fake_pystray.Menu = _FakeMenu
    fake_pystray.MenuItem = _FakeMenuItem
    monkeypatch.setitem(sys.modules, "pystray", fake_pystray)
    monkeypatch.delitem(sys.modules, "src.ui.tray_icon", raising=False)
    return importlib.import_module("src.ui.tray_icon")


def _center_is_green(image) -> bool:
    red, green, blue, alpha = image.getpixel((8, 8))
    return alpha == 255 and green > red and green > blue


def _center_is_orange(image) -> bool:
    red, green, blue, alpha = image.getpixel((8, 8))
    return alpha == 255 and red > 200 and green > 120 and blue < 80


def _make_meta_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT)")
    return conn


def _make_root():
    import tkinter as tk

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"需要图形环境: {exc}")
    root.withdraw()
    return root


def _click_button(root, target: str) -> None:
    for widget in _walk_widgets(root):
        if _widget_text(widget) == target and hasattr(widget, "invoke"):
            widget.invoke()
            return
    root.after(50, lambda: _click_button(root, target))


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

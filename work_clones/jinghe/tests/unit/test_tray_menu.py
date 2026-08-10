from pathlib import Path

import pytest
import win32con

from src.gui import tray_menu as menu_mod
from src.gui.tray import MenuItem, TrayIcon, TrayMenu, WM_TRAY


def test_menu_item_defaults() -> None:
    item = MenuItem()
    other = MenuItem()

    assert item.label == ""
    assert item.callback is None
    assert item.enabled is True
    assert item.checked is False
    assert item.radio is False
    assert item.submenu is None
    assert other.submenu is None
    assert item.separator is False


def test_empty_menu_raises() -> None:
    with pytest.raises(ValueError):
        TrayMenu([])


def test_update_item_missing_label_raises() -> None:
    menu = TrayMenu([MenuItem(label="运行")])

    with pytest.raises(KeyError):
        menu.update_item("不存在", checked=True)


def test_update_item_unknown_field_raises() -> None:
    menu = TrayMenu([MenuItem(label="运行")])

    with pytest.raises(ValueError):
        menu.update_item("运行", unknown_field=1)


def test_update_item_changes_fields() -> None:
    item = MenuItem(label="运行", checked=False, enabled=True)
    menu = TrayMenu([item])

    menu.update_item("运行", label="暂停", checked=True, enabled=False)

    assert item.label == "暂停"
    assert item.checked is True
    assert item.enabled is False


def test_update_item_finds_submenu_item() -> None:
    child = MenuItem(label="INFO", checked=True)
    menu = TrayMenu([MenuItem(label="日志级别", submenu=[child])])

    menu.update_item("INFO", checked=False)

    assert child.checked is False


def test_safe_call_swallows_callback_exception() -> None:
    menu = TrayMenu([MenuItem(label="坏回调")])

    def bad_callback() -> None:
        raise RuntimeError("boom")

    menu._safe_call(bad_callback)


def test_show_invokes_win32_flow_and_callback(monkeypatch) -> None:
    calls = {"append": [], "destroy": [], "callback": 0, "events": []}
    handles = iter([10, 11])

    monkeypatch.setattr(menu_mod.win32gui, "CreatePopupMenu", lambda: next(handles))
    monkeypatch.setattr(
        menu_mod.win32gui,
        "AppendMenu",
        lambda *args: calls["append"].append(args),
    )
    monkeypatch.setattr(
        menu_mod.win32gui,
        "SetForegroundWindow",
        lambda hwnd: calls.setdefault("foreground", hwnd),
    )
    monkeypatch.setattr(
        menu_mod.win32gui,
        "TrackPopupMenu",
        lambda *args: (calls.__setitem__("track", args), TrayMenu.MENU_ID_BASE)[1],
    )
    monkeypatch.setattr(
        menu_mod.win32gui,
        "PostMessage",
        lambda *args: calls.setdefault("post", args),
    )

    def destroy_menu(hmenu: int) -> None:
        calls["destroy"].append(hmenu)
        calls["events"].append(f"destroy-{hmenu}")

    def on_run() -> None:
        calls["callback"] = 1
        calls["events"].append("callback")

    monkeypatch.setattr(menu_mod.win32gui, "DestroyMenu", destroy_menu)
    menu = TrayMenu(
        [
            MenuItem(label="运行", callback=on_run),
            MenuItem(separator=True),
            MenuItem(label="更多", submenu=[MenuItem(label="子项")]),
        ]
    )

    menu.show(100, 12, 34)

    assert calls["foreground"] == 100
    track_args = calls["track"]
    assert track_args[0] == 10
    assert track_args[1] == win32con.TPM_RIGHTBUTTON | win32con.TPM_RETURNCMD
    assert track_args[2:6] == (12, 34, 0, 100)
    assert calls["post"] == (100, win32con.WM_NULL, 0, 0)
    assert calls["callback"] == 1
    assert calls["destroy"] == [10]
    assert calls["events"] == ["destroy-10", "callback"]
    assert any(args[1] == win32con.MF_SEPARATOR for args in calls["append"])
    assert any(args[1] & win32con.MF_POPUP for args in calls["append"])


def test_show_can_return_callback_after_menu_destroy(monkeypatch) -> None:
    calls = {"destroyed": False, "callback": 0}

    monkeypatch.setattr(menu_mod.win32gui, "CreatePopupMenu", lambda: 10)
    monkeypatch.setattr(menu_mod.win32gui, "AppendMenu", lambda *args: None)
    monkeypatch.setattr(menu_mod.win32gui, "SetForegroundWindow", lambda hwnd: None)
    monkeypatch.setattr(
        menu_mod.win32gui,
        "TrackPopupMenu",
        lambda *args: TrayMenu.MENU_ID_BASE,
    )
    monkeypatch.setattr(menu_mod.win32gui, "PostMessage", lambda *args: None)
    monkeypatch.setattr(
        menu_mod.win32gui,
        "DestroyMenu",
        lambda hmenu: calls.__setitem__("destroyed", True),
    )
    menu = TrayMenu(
        [MenuItem(label="运行", callback=lambda: calls.__setitem__("callback", 1))]
    )

    callback = menu.show(100, 12, 34, execute_callback=False)

    assert calls["destroyed"] is True
    assert calls["callback"] == 0
    assert callback is not None
    callback()
    assert calls["callback"] == 1


def test_show_destroy_menu_even_when_track_raises(monkeypatch) -> None:
    destroyed = []

    monkeypatch.setattr(menu_mod.win32gui, "CreatePopupMenu", lambda: 10)
    monkeypatch.setattr(menu_mod.win32gui, "AppendMenu", lambda *args: None)
    monkeypatch.setattr(menu_mod.win32gui, "SetForegroundWindow", lambda hwnd: None)
    monkeypatch.setattr(
        menu_mod.win32gui,
        "TrackPopupMenu",
        lambda *args: (_ for _ in ()).throw(OSError("track failed")),
    )
    monkeypatch.setattr(
        menu_mod.win32gui,
        "DestroyMenu",
        lambda hmenu: destroyed.append(hmenu),
    )
    menu = TrayMenu([MenuItem(label="运行")])

    with pytest.raises(OSError):
        menu.show(100, 12, 34)

    assert destroyed == [10]


def test_tray_icon_right_click_uses_menu(monkeypatch, tmp_path: Path) -> None:
    icon = tmp_path / "idle.ico"
    icon.write_bytes(b"ico")
    shown = []
    clicked = []
    tray = TrayIcon(icon, on_right_click=lambda: clicked.append(1))
    tray.hwnd = 100
    tray.set_menu(
        type(
            "FakeMenu",
            (),
            {
                "show": lambda self, hwnd, x, y, **kwargs: shown.append(
                    (hwnd, x, y, kwargs)
                )
            },
        )()
    )
    monkeypatch.setattr("src.gui.tray.win32gui.GetCursorPos", lambda: (12, 34))
    monkeypatch.setattr("src.gui.tray.win32gui.DefWindowProc", lambda *args: 0)

    tray._wnd_proc(100, WM_TRAY, 0, win32con.WM_RBUTTONUP)

    assert shown == [(100, 12, 34, {"execute_callback": False})]
    assert clicked == []


def test_set_menu_none_restores_on_right_click(monkeypatch, tmp_path: Path) -> None:
    icon = tmp_path / "idle.ico"
    icon.write_bytes(b"ico")
    clicked = []
    tray = TrayIcon(icon, on_right_click=lambda: clicked.append(1))
    tray.hwnd = 100
    tray.set_menu(TrayMenu([MenuItem(label="运行")]))
    tray.set_menu(None)
    monkeypatch.setattr("src.gui.tray.win32gui.DefWindowProc", lambda *args: 0)

    tray._wnd_proc(100, WM_TRAY, 0, win32con.WM_RBUTTONUP)

    assert clicked == [1]

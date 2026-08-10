import logging
import threading
import time
from pathlib import Path

import pytest
import win32con
import win32gui

from src.gui import tray as tray_mod
from src.gui.tray import SINGLE_CLICK_DEFER_MS, WM_RUN_MENU_CALLBACK, WM_TRAY, TrayIcon


class FakeWndClass:
    lpfnWndProc = None
    lpszClassName = ""


def _version4_lparam(event: int, icon_id: int = TrayIcon.NID_ID) -> int:
    return event | (icon_id << 16)


@pytest.fixture
def icon_file(tmp_path: Path) -> Path:
    path = tmp_path / "idle.ico"
    path.write_bytes(b"ico")
    return path


@pytest.fixture
def win32_mocks(monkeypatch):
    calls = {
        "shell": [],
        "destroy_icon": [],
        "destroy_window": [],
        "unregister": [],
        "load_image": [],
        "translate": [],
        "dispatch": [],
    }
    handles = iter([200, 201, 202, 203])

    def fake_get_system_metrics(metric: int) -> int:
        return {
            win32con.SM_CXSMICON: 20,
            win32con.SM_CYSMICON: 22,
        }.get(metric, 0)

    def fake_load_image(*args):
        calls["load_image"].append(args)
        return next(handles)

    monkeypatch.setattr(tray_mod.win32api, "GetModuleHandle", lambda _: 1)
    monkeypatch.setattr(tray_mod.win32api, "GetSystemMetrics", fake_get_system_metrics)
    monkeypatch.setattr(tray_mod.win32gui, "WNDCLASS", FakeWndClass)
    monkeypatch.setattr(tray_mod.win32gui, "RegisterClass", lambda _: "class")
    monkeypatch.setattr(tray_mod.win32gui, "CreateWindow", lambda *args: 100)
    monkeypatch.setattr(tray_mod.win32gui, "LoadImage", fake_load_image)
    monkeypatch.setattr(tray_mod.win32gui, "LoadIcon", lambda *args: 999)
    monkeypatch.setattr(
        tray_mod.win32gui,
        "Shell_NotifyIcon",
        lambda action, nid: calls["shell"].append((action, nid)),
    )
    monkeypatch.setattr(
        tray_mod.win32gui,
        "DestroyIcon",
        lambda hicon: calls["destroy_icon"].append(hicon),
    )
    monkeypatch.setattr(
        tray_mod.win32gui,
        "DestroyWindow",
        lambda hwnd: calls["destroy_window"].append(hwnd),
    )
    monkeypatch.setattr(
        tray_mod.win32gui,
        "UnregisterClass",
        lambda atom, hinst: calls["unregister"].append((atom, hinst)),
    )
    monkeypatch.setattr(tray_mod.win32gui, "PeekMessage", lambda *args: (0, None))
    monkeypatch.setattr(
        tray_mod.win32gui,
        "TranslateMessage",
        lambda msg: calls["translate"].append(msg),
    )
    monkeypatch.setattr(
        tray_mod.win32gui,
        "DispatchMessage",
        lambda msg: calls["dispatch"].append(msg),
    )
    monkeypatch.setattr(tray_mod.win32gui, "PostQuitMessage", lambda code: None)
    monkeypatch.setattr(tray_mod.win32gui, "DefWindowProc", lambda *args: 0)
    return calls


def test_constants() -> None:
    assert WM_TRAY == win32con.WM_USER + 20
    assert WM_RUN_MENU_CALLBACK == win32con.WM_APP + 1
    assert tray_mod.NIM_SETVERSION == 4
    assert tray_mod.NOTIFYICON_VERSION_4 == 4
    assert tray_mod.NIN_SELECT == win32con.WM_USER
    assert tray_mod.NIN_KEYSELECT == win32con.WM_USER + 1
    assert SINGLE_CLICK_DEFER_MS == 500


def test_missing_icon_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        TrayIcon(tmp_path / "missing.ico")


def test_long_tooltip_raises(icon_file: Path) -> None:
    with pytest.raises(ValueError):
        TrayIcon(icon_file, tooltip="x" * 200)


def test_set_icon_before_show_raises(icon_file: Path) -> None:
    new_icon = icon_file.with_name("new.ico")
    new_icon.write_bytes(b"ico")
    tray = TrayIcon(icon_file)

    with pytest.raises(RuntimeError):
        tray.set_icon(new_icon)


def test_set_tooltip_before_show_raises(icon_file: Path) -> None:
    tray = TrayIcon(icon_file)

    with pytest.raises(RuntimeError):
        tray.set_tooltip("new")


def test_show_and_hide_are_idempotent(icon_file: Path, win32_mocks) -> None:
    tray = TrayIcon(icon_file)

    tray.show()
    tray.show()
    tray.hide()
    tray.hide()

    add_calls = [item for item in win32_mocks["shell"] if item[0] == win32gui.NIM_ADD]
    delete_calls = [
        item for item in win32_mocks["shell"] if item[0] == win32gui.NIM_DELETE
    ]
    assert len(add_calls) == 1
    assert len(delete_calls) == 1


def test_hide_then_show_recreates_resources(icon_file: Path, win32_mocks) -> None:
    tray = TrayIcon(icon_file)

    tray.show()
    tray.hide()
    tray.show()

    add_calls = [item for item in win32_mocks["shell"] if item[0] == win32gui.NIM_ADD]
    assert len(add_calls) == 2


def test_show_sets_notify_icon_version(icon_file: Path, win32_mocks) -> None:
    tray = TrayIcon(icon_file)

    tray.show()

    version_calls = [
        item for item in win32_mocks["shell"] if item[0] == tray_mod.NIM_SETVERSION
    ]
    assert len(version_calls) == 1
    assert version_calls[0][1][7] == tray_mod.NOTIFYICON_VERSION_4


def test_set_version_logs_and_swallows_failure(
    monkeypatch,
    caplog,
    icon_file: Path,
) -> None:
    def fail_shell(action: int, nid: tuple[object, ...]) -> None:
        raise RuntimeError("boom")

    tray = TrayIcon(icon_file)
    tray.hwnd = 100
    monkeypatch.setattr(tray_mod.win32gui, "Shell_NotifyIcon", fail_shell)
    caplog.set_level(logging.WARNING)

    tray._set_version()

    assert "NIM_SETVERSION" in caplog.text


def test_set_tooltip_after_show(icon_file: Path, win32_mocks) -> None:
    tray = TrayIcon(icon_file)
    tray.show()

    tray.set_tooltip("new tip")

    action, nid = win32_mocks["shell"][-1]
    assert action == win32gui.NIM_MODIFY
    assert nid[-1] == "new tip"


def test_set_tooltip_after_show_rejects_long_text(icon_file: Path, win32_mocks) -> None:
    tray = TrayIcon(icon_file)
    tray.show()

    with pytest.raises(ValueError):
        tray.set_tooltip("x" * 200)


def test_set_icon_releases_old_icon(icon_file: Path, tmp_path: Path, win32_mocks) -> None:
    tray = TrayIcon(icon_file)
    new_icon = tmp_path / "new.ico"
    new_icon.write_bytes(b"ico")

    tray.show()
    tray.set_icon(new_icon)

    action, nid = win32_mocks["shell"][-1]
    assert action == win32gui.NIM_MODIFY
    assert nid[4] == 201
    assert win32_mocks["destroy_icon"] == [200]


def test_set_icon_missing_file_raises(icon_file: Path, win32_mocks, tmp_path: Path) -> None:
    tray = TrayIcon(icon_file)
    tray.show()

    with pytest.raises(FileNotFoundError):
        tray.set_icon(tmp_path / "missing.ico")


def test_stop_before_show_is_safe(icon_file: Path) -> None:
    tray = TrayIcon(icon_file)

    tray.stop()


def test_run_requires_show(icon_file: Path) -> None:
    tray = TrayIcon(icon_file)

    with pytest.raises(RuntimeError):
        tray.run()


def test_stop_exits_run_loop(icon_file: Path, win32_mocks) -> None:
    tray = TrayIcon(icon_file)
    tray.show()
    threading_timer = threading.Timer(0.02, tray.stop)
    threading_timer.start()
    started = time.perf_counter()

    tray.run()

    assert time.perf_counter() - started < 0.2


def test_run_dispatches_peeked_message(monkeypatch, icon_file: Path, win32_mocks) -> None:
    tray = TrayIcon(icon_file)
    message = object()
    peek_calls = []
    tray.show()

    def fake_peek(hwnd: object, min_msg: int, max_msg: int, flags: int):
        assert hwnd is None
        assert min_msg == 0
        assert max_msg == 0
        assert flags == win32con.PM_REMOVE
        if not peek_calls:
            peek_calls.append(1)
            return (1, message)
        return (0, None)

    def fake_dispatch(msg: object) -> None:
        win32_mocks["dispatch"].append(msg)
        tray.stop()

    monkeypatch.setattr(tray_mod.win32gui, "PeekMessage", fake_peek)
    monkeypatch.setattr(tray_mod.win32gui, "DispatchMessage", fake_dispatch)

    tray.run()

    assert win32_mocks["translate"] == [message]
    assert win32_mocks["dispatch"] == [message]


def test_single_click_after_defer(monkeypatch, icon_file: Path) -> None:
    monkeypatch.setattr(tray_mod, "SINGLE_CLICK_DEFER_MS", 20)
    fired = []
    tray = TrayIcon(icon_file, on_left_click=lambda: fired.append(1))

    tray._defer_left_click()
    assert fired == []
    time.sleep(0.08)

    assert fired == [1]


def test_double_click_cancels_single(monkeypatch, icon_file: Path) -> None:
    monkeypatch.setattr(tray_mod, "SINGLE_CLICK_DEFER_MS", 80)
    fired_single = []
    fired_double = []
    tray = TrayIcon(
        icon_file,
        on_left_click=lambda: fired_single.append(1),
        on_double_click=lambda: fired_double.append(1),
    )

    tray._defer_left_click()
    time.sleep(0.02)
    tray._cancel_left_click_timer()
    tray._safe_call(tray.on_double_click)
    time.sleep(0.12)

    assert fired_single == []
    assert fired_double == [1]


def test_safe_call_swallows_exception(icon_file: Path) -> None:
    def bad_callback() -> None:
        raise RuntimeError("boom")

    tray = TrayIcon(icon_file, on_left_click=bad_callback)

    tray._safe_call(tray.on_left_click)


def test_wnd_proc_routes_double_and_right_click(icon_file: Path, win32_mocks) -> None:
    fired_double = []
    fired_right = []
    tray = TrayIcon(
        icon_file,
        on_double_click=lambda: fired_double.append(1),
        on_right_click=lambda: fired_right.append(1),
    )

    tray._wnd_proc(100, WM_TRAY, 0, win32con.WM_LBUTTONDBLCLK)
    tray._wnd_proc(100, WM_TRAY, 0, win32con.WM_RBUTTONUP)

    assert fired_double == [1]
    assert fired_right == [1]


def test_wnd_proc_routes_version_4_left_click_loword(
    monkeypatch,
    icon_file: Path,
    win32_mocks,
) -> None:
    fired = []
    tray = TrayIcon(icon_file)
    monkeypatch.setattr(tray, "_defer_left_click", lambda: fired.append(1))

    tray._wnd_proc(100, WM_TRAY, 0, _version4_lparam(win32con.WM_LBUTTONUP))

    assert fired == [1]


def test_wnd_proc_routes_version_4_right_click_loword(icon_file: Path, win32_mocks) -> None:
    fired = []
    tray = TrayIcon(icon_file, on_right_click=lambda: fired.append(1))

    tray._wnd_proc(100, WM_TRAY, 0, _version4_lparam(win32con.WM_RBUTTONUP))

    assert fired == [1]


def test_wnd_proc_routes_context_menu_to_bound_menu(
    monkeypatch,
    icon_file: Path,
    win32_mocks,
) -> None:
    calls = []

    class FakeMenu:
        def show(self, hwnd: int, x: int, y: int, **kwargs) -> None:
            calls.append((hwnd, x, y, kwargs))

    tray = TrayIcon(icon_file)
    tray.hwnd = 100
    tray.set_menu(FakeMenu())
    monkeypatch.setattr(tray_mod.win32gui, "GetCursorPos", lambda: (11, 22))

    tray._wnd_proc(100, WM_TRAY, 0, _version4_lparam(win32con.WM_CONTEXTMENU))

    assert calls == [(100, 11, 22, {"execute_callback": False})]


def test_menu_callback_runs_on_deferred_window_message(
    monkeypatch,
    icon_file: Path,
    win32_mocks,
) -> None:
    posted = []
    fired = []
    tray = TrayIcon(icon_file)
    tray.hwnd = 100
    monkeypatch.setattr(
        tray_mod.win32gui,
        "PostMessage",
        lambda *args: posted.append(args),
    )

    tray._queue_menu_callback(lambda: fired.append(1))

    assert fired == []
    assert posted == [(100, WM_RUN_MENU_CALLBACK, 0, 0)]

    tray._wnd_proc(100, WM_RUN_MENU_CALLBACK, 0, 0)

    assert fired == [1]


def test_show_menu_defers_selected_callback(
    monkeypatch,
    icon_file: Path,
    win32_mocks,
) -> None:
    shown = []
    posted = []
    fired = []

    class FakeMenu:
        def show(self, hwnd: int, x: int, y: int, **kwargs):
            shown.append((hwnd, x, y, kwargs))
            return lambda: fired.append(1)

    tray = TrayIcon(icon_file)
    tray.hwnd = 100
    tray.set_menu(FakeMenu())
    monkeypatch.setattr(tray_mod.win32gui, "GetCursorPos", lambda: (12, 34))
    monkeypatch.setattr(
        tray_mod.win32gui,
        "PostMessage",
        lambda *args: posted.append(args),
    )

    tray._show_menu()

    assert shown == [(100, 12, 34, {"execute_callback": False})]
    assert fired == []
    assert posted == [(100, WM_RUN_MENU_CALLBACK, 0, 0)]

    tray._wnd_proc(100, WM_RUN_MENU_CALLBACK, 0, 0)

    assert fired == [1]


@pytest.mark.parametrize("event", [tray_mod.NIN_SELECT, tray_mod.NIN_KEYSELECT])
def test_wnd_proc_routes_nin_select_to_left_click(
    monkeypatch,
    icon_file: Path,
    win32_mocks,
    event: int,
) -> None:
    fired = []
    tray = TrayIcon(icon_file)
    monkeypatch.setattr(tray, "_defer_left_click", lambda: fired.append(1))

    tray._wnd_proc(100, WM_TRAY, 0, _version4_lparam(event))

    assert fired == [1]


def test_load_image_falls_back_to_default_icon(
    monkeypatch,
    icon_file: Path,
    win32_mocks,
) -> None:
    monkeypatch.setattr(
        tray_mod.win32gui,
        "LoadImage",
        lambda *args: (_ for _ in ()).throw(OSError("bad ico")),
    )
    tray = TrayIcon(icon_file)

    tray.show()

    action, nid = next(item for item in win32_mocks["shell"] if item[0] == win32gui.NIM_ADD)
    assert action == win32gui.NIM_ADD
    assert nid[4] == 999


def test_load_icon_uses_system_small_icon_size(icon_file: Path, win32_mocks) -> None:
    tray = TrayIcon(icon_file)

    tray.show()

    assert win32_mocks["load_image"][0][3:5] == (20, 22)

from __future__ import annotations

import logging
import threading
from pathlib import Path

import pytest
import win32gui

from src.gui import notify_throttle as throttle_mod
from src.gui import tray as tray_mod
from src.gui.notify_throttle import NotifyThrottle
from src.gui.tray import WM_TRAY, TrayIcon


@pytest.fixture()
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    current = [1000.0]
    monkeypatch.setattr(throttle_mod.time, "time", lambda: current[0])
    return current


@pytest.fixture()
def icon_file(tmp_path: Path) -> Path:
    path = tmp_path / "idle.ico"
    path.write_bytes(b"ico")
    return path


@pytest.fixture()
def shown_tray(icon_file: Path) -> TrayIcon:
    tray = TrayIcon(icon_file, tooltip="镜合")
    tray._shown = True
    tray.hwnd = 100
    tray._hicon = 200
    return tray


@pytest.fixture()
def shell_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, tuple[object, ...]]]:
    calls: list[tuple[int, tuple[object, ...]]] = []

    def fake_shell(action: int, nid: tuple[object, ...]) -> None:
        calls.append((action, nid))

    monkeypatch.setattr(tray_mod.win32gui, "Shell_NotifyIcon", fake_shell)
    return calls


def test_should_send_first_call_returns_true(clock: list[float]) -> None:
    throttle = NotifyThrottle(window_seconds=60)

    assert throttle.should_send("same") is True


def test_should_send_repeated_call_inside_window_returns_false(clock: list[float]) -> None:
    throttle = NotifyThrottle(window_seconds=60)

    assert throttle.should_send("same") is True
    assert throttle.should_send("same") is False


def test_should_send_after_window_returns_true(clock: list[float]) -> None:
    throttle = NotifyThrottle(window_seconds=60)

    assert throttle.should_send("same") is True
    clock[0] += 61

    assert throttle.should_send("same") is True


def test_should_send_different_keys_are_independent(clock: list[float]) -> None:
    throttle = NotifyThrottle(window_seconds=60)

    assert throttle.should_send("one") is True
    assert throttle.should_send("two") is True
    assert throttle.should_send("one") is False


def test_reset_key_allows_key_to_send_again(clock: list[float]) -> None:
    throttle = NotifyThrottle(window_seconds=60)

    throttle.should_send("one")
    throttle.should_send("two")
    throttle.reset("one")

    assert throttle.should_send("one") is True
    assert throttle.should_send("two") is False


def test_reset_none_allows_all_keys_to_send_again(clock: list[float]) -> None:
    throttle = NotifyThrottle(window_seconds=60)

    throttle.should_send("one")
    throttle.should_send("two")
    throttle.reset()

    assert throttle.should_send("one") is True
    assert throttle.should_send("two") is True


def test_throttle_uses_threading_lock() -> None:
    throttle = NotifyThrottle()

    assert isinstance(throttle._lock, type(threading.Lock()))


def test_notify_returns_false_when_not_shown(
    icon_file: Path,
    shell_calls: list[tuple[int, tuple[object, ...]]],
) -> None:
    tray = TrayIcon(icon_file)

    assert tray.notify("title", "message") is False
    assert shell_calls == []


def test_notify_rejects_invalid_icon_type(shown_tray: TrayIcon) -> None:
    with pytest.raises(ValueError):
        shown_tray.notify("title", "message", icon_type="invalid")


def test_notify_sends_ten_element_nid(
    shown_tray: TrayIcon,
    shell_calls: list[tuple[int, tuple[object, ...]]],
) -> None:
    assert shown_tray.notify("title", "message", timeout_seconds=7) is True

    action, nid = shell_calls[-1]
    assert action == win32gui.NIM_MODIFY
    assert len(nid) == 10
    assert nid[:6] == (100, TrayIcon.NID_ID, nid[2], WM_TRAY, 200, "镜合")
    assert nid[2] & win32gui.NIF_INFO
    assert nid[6:] == ("message", 7000, "title", win32gui.NIIF_INFO)


def test_notify_truncates_title_and_message(
    shown_tray: TrayIcon,
    shell_calls: list[tuple[int, tuple[object, ...]]],
) -> None:
    assert shown_tray.notify("t" * 100, "m" * 300, icon_type="warning") is True

    _action, nid = shell_calls[-1]
    assert len(nid[6]) == 255
    assert len(nid[8]) == 63
    assert nid[9] == win32gui.NIIF_WARNING


def test_notify_throttles_same_title_and_message(
    shown_tray: TrayIcon,
    shell_calls: list[tuple[int, tuple[object, ...]]],
) -> None:
    assert shown_tray.notify("same", "message") is True
    assert shown_tray.notify("same", "message") is False

    assert len(shell_calls) == 1


def test_notify_does_not_throttle_different_message(
    shown_tray: TrayIcon,
    shell_calls: list[tuple[int, tuple[object, ...]]],
) -> None:
    assert shown_tray.notify("same", "one") is True
    assert shown_tray.notify("same", "two") is True

    assert len(shell_calls) == 2


def test_notify_returns_false_and_logs_when_shell_fails(
    shown_tray: TrayIcon,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail_shell(action: int, nid: tuple[object, ...]) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(tray_mod.win32gui, "Shell_NotifyIcon", fail_shell)
    caplog.set_level(logging.ERROR)

    assert shown_tray.notify("title", "message") is False
    assert "发送气泡通知失败" in caplog.text

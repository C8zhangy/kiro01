from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.config import Config  # noqa: E402
from src import device_monitor as device_monitor_mod  # noqa: E402
from src.device_monitor import DeviceMonitor  # noqa: E402
from src.manager import SyncManager, SyncPair  # noqa: E402
from src.state import SyncState  # noqa: E402


class FakeManager:
    def __init__(self, pairs: list[SyncPair] | None = None) -> None:
        self.pairs = pairs or []
        self.running = True
        self.calls: list[tuple[str, str]] = []

    def is_running(self) -> bool:
        return self.running

    def get_pairs(self) -> list[SyncPair]:
        return list(self.pairs)

    def pause_pair(self, pair_id: str) -> None:
        self.calls.append(("pause", pair_id))

    def resume_pair(self, pair_id: str) -> None:
        self.calls.append(("resume", pair_id))

    def restart_watcher(self, pair_id: str) -> None:
        self.calls.append(("restart", pair_id))

    def trigger_manual_sync(self, pair_id: str) -> None:
        self.calls.append(("sync", pair_id))


class FakeTray:
    def __init__(self) -> None:
        self.notifications: list[tuple[str, str, str, int]] = []

    def notify(
        self,
        title: str,
        message: str,
        icon_type: str = "info",
        timeout_seconds: int = 5,
    ) -> bool:
        self.notifications.append((title, message, icon_type, timeout_seconds))
        return True


def make_monitor(
    tmp_path: Path,
    pairs: list[SyncPair] | None = None,
) -> tuple[DeviceMonitor, FakeManager, FakeTray]:
    manager = FakeManager(pairs)
    tray = FakeTray()
    return DeviceMonitor(manager, tray, interval=1), manager, tray


def test_start_stop_are_idempotent(tmp_path: Path) -> None:
    monitor, _manager, _tray = make_monitor(tmp_path)
    monitor.start()
    first_thread = monitor._thread
    monitor.start()

    assert first_thread is monitor._thread
    assert monitor.is_running()
    assert first_thread is not None
    assert first_thread.daemon

    monitor.stop()
    monitor.stop()

    assert not monitor.is_running()


def test_start_requires_running_manager(tmp_path: Path) -> None:
    monitor, manager, _tray = make_monitor(tmp_path)
    manager.running = False

    with pytest.raises(RuntimeError):
        monitor.start()


def test_is_accessible_true_for_existing_readable_path(tmp_path: Path) -> None:
    monitor, _manager, _tray = make_monitor(tmp_path)

    assert monitor._is_accessible(tmp_path) is True


def test_is_accessible_false_for_missing_path(tmp_path: Path) -> None:
    monitor, _manager, _tray = make_monitor(tmp_path)

    assert monitor._is_accessible(tmp_path / "missing") is False


def test_is_accessible_returns_false_on_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shutdown_calls: list[tuple[bool, bool]] = []

    class SlowFuture:
        def result(self, timeout: float) -> bool:
            raise device_monitor_mod.FuturesTimeout()

    class FakePool:
        def __init__(self, max_workers: int) -> None:
            self.max_workers = max_workers

        def submit(self, func: object) -> SlowFuture:
            return SlowFuture()

        def shutdown(self, wait: bool, cancel_futures: bool) -> None:
            shutdown_calls.append((wait, cancel_futures))

    monkeypatch.setattr(device_monitor_mod, "ThreadPoolExecutor", FakePool)
    monitor, _manager, _tray = make_monitor(tmp_path)

    assert monitor._is_accessible(tmp_path) is False
    assert shutdown_calls == [(False, True)]


def test_disconnect_requires_two_failed_checks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder_a = tmp_path / "a"
    folder_b = tmp_path / "b"
    pair = SyncPair("pair-a", folder_a, folder_b)
    monitor, manager, tray = make_monitor(tmp_path, [pair])
    access = {folder_a: False, folder_b: True}
    monkeypatch.setattr(monitor, "_is_accessible", lambda path: access[path])

    monitor._check_all_pairs()
    assert manager.calls == []
    assert monitor.get_disconnected_pairs() == set()

    monitor._check_all_pairs()
    assert manager.calls == [("pause", "pair-a")]
    assert monitor.get_disconnected_pairs() == {"pair-a"}
    assert tray.notifications[-1][2] == "warning"


def test_reconnect_restarts_syncs_resumes_and_notifies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder_a = tmp_path / "a"
    folder_b = tmp_path / "b"
    pair = SyncPair("pair-a", folder_a, folder_b)
    monitor, manager, tray = make_monitor(tmp_path, [pair])
    access = {folder_a: False, folder_b: True}
    monkeypatch.setattr(monitor, "_is_accessible", lambda path: access[path])

    monitor._check_all_pairs()
    monitor._check_all_pairs()
    access[folder_a] = True
    monitor._check_all_pairs()
    assert manager.calls == [("pause", "pair-a")]

    monitor._check_all_pairs()

    assert manager.calls == [
        ("pause", "pair-a"),
        ("restart", "pair-a"),
        ("sync", "pair-a"),
        ("resume", "pair-a"),
    ]
    assert monitor.get_disconnected_pairs() == set()
    assert tray.notifications[-1][2] == "info"


def test_multi_pair_disconnect_is_isolated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pair_a = SyncPair("pair-a", tmp_path / "a1", tmp_path / "a2")
    pair_b = SyncPair("pair-b", tmp_path / "b1", tmp_path / "b2")
    monitor, manager, _tray = make_monitor(tmp_path, [pair_a, pair_b])
    access = {
        pair_a.folder_a: False,
        pair_a.folder_b: True,
        pair_b.folder_a: True,
        pair_b.folder_b: True,
    }
    monkeypatch.setattr(monitor, "_is_accessible", lambda path: access[path])

    monitor._check_all_pairs()
    monitor._check_all_pairs()

    assert manager.calls == [("pause", "pair-a")]
    assert monitor.get_disconnected_pairs() == {"pair-a"}


def make_sync_manager(tmp_path: Path) -> SyncManager:
    config = Config(tmp_path / "app.toml")
    config.load()
    state = SyncState(tmp_path / "state.json")
    state.load()
    return SyncManager(config, state)


def add_mock_pair(manager: SyncManager, tmp_path: Path) -> tuple[Mock, Mock]:
    pair = SyncPair("pair-a", tmp_path / "a", tmp_path / "b")
    watchers = (Mock(), Mock())
    manager._pairs[pair.id] = pair
    manager._watchers[pair.id] = watchers
    return watchers


def test_manager_pause_resume_pair(tmp_path: Path) -> None:
    manager = make_sync_manager(tmp_path)
    watchers = add_mock_pair(manager, tmp_path)

    manager.pause_pair("pair-a")
    manager.resume_pair("pair-a")

    watchers[0].pause.assert_called_once_with()
    watchers[1].pause.assert_called_once_with()
    watchers[0].resume.assert_called_once_with()
    watchers[1].resume.assert_called_once_with()


def test_manager_pair_methods_raise_for_unknown_pair(tmp_path: Path) -> None:
    manager = make_sync_manager(tmp_path)

    with pytest.raises(KeyError):
        manager.pause_pair("missing")
    with pytest.raises(KeyError):
        manager.resume_pair("missing")
    with pytest.raises(KeyError):
        manager.restart_watcher("missing")


def test_manager_restart_watcher_stops_old_and_starts_new(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = make_sync_manager(tmp_path)
    old_watchers = add_mock_pair(manager, tmp_path)
    new_watchers = (Mock(), Mock())
    stop_watchers = Mock()
    start_watchers = Mock()

    monkeypatch.setattr(manager, "_stop_watchers", stop_watchers)
    monkeypatch.setattr(manager, "_make_watchers", Mock(return_value=new_watchers))
    monkeypatch.setattr(manager, "_start_watchers", start_watchers)

    manager.restart_watcher("pair-a")

    stop_watchers.assert_called_once_with(old_watchers)
    manager._make_watchers.assert_called_once_with("pair-a", tmp_path / "a", tmp_path / "b")
    start_watchers.assert_called_once_with(new_watchers)
    assert manager._watchers["pair-a"] is new_watchers

from dataclasses import dataclass
from pathlib import Path

import pytest

from src.gui import tray_app as app_mod
from src.gui import tray_app_menu as menu_mod
from src.gui.tray_app import (
    ICON_FILES,
    STATE_ERROR,
    STATE_IDLE,
    STATE_PAUSED,
    STATE_SYNCING,
    TrayApp,
)
from src.utils.timestamp import now_str


@dataclass
class FakeStats:
    success: int = 0
    failed: int = 0
    skipped: int = 0
    today_count: int = 0
    last_sync: str = ""


@dataclass
class FakePair:
    id: str
    folder_a: Path
    folder_b: Path
    enabled: bool = True


class FakeConfig:
    def __init__(self) -> None:
        self.values = {
            "sync.mode": "auto",
            "sync.conflict_strategy": "timestamp",
            "delete.strategy": "recycle",
            "logging.level": "INFO",
        }
        self.set_calls = []

    def get(self, key: str, default=None):
        return self.values.get(key, default)

    def set(self, key: str, value) -> None:
        self.values[key] = value
        self.set_calls.append((key, value))


class FakeResolver:
    def __init__(self) -> None:
        self.strategy = "timestamp"

    def set_strategy(self, strategy: str) -> None:
        self.strategy = strategy


class FakeSyncer:
    def __init__(self) -> None:
        self.delete_strategy = "recycle"


class FakeManager:
    def __init__(self) -> None:
        self._running = True
        self._stats = FakeStats()
        self._pairs = []
        self.paused = 0
        self.resumed = 0
        self.manual_syncs = []
        self._resolver = FakeResolver()
        self._syncer = FakeSyncer()

    def is_running(self) -> bool:
        return self._running

    def get_stats(self) -> FakeStats:
        return self._stats

    def get_pairs(self):
        return list(self._pairs)

    def pause_all(self) -> None:
        self.paused += 1

    def resume_all(self) -> None:
        self.resumed += 1

    def trigger_manual_sync(self, pair_id: str) -> None:
        self.manual_syncs.append(pair_id)


class FakeIcon:
    instances = []

    def __init__(self, icon_path, tooltip="", on_double_click=None, **kwargs) -> None:
        self.icon_path = icon_path
        self.tooltip = tooltip
        self.on_double_click = on_double_click
        self.icons = []
        self.tooltips = []
        self.menu = None
        self.shown = False
        self.stopped = False
        self.hidden = False
        self.safe_calls = 0
        FakeIcon.instances.append(self)

    def show(self) -> None:
        self.shown = True

    def set_menu(self, menu) -> None:
        self.menu = menu

    def run(self) -> None:
        return

    def stop(self) -> None:
        self.stopped = True

    def hide(self) -> None:
        self.hidden = True

    def set_icon(self, icon_path: Path) -> None:
        self.icons.append(icon_path)

    def set_tooltip(self, text: str) -> None:
        self.tooltips.append(text)

    def post_callback(self, callback) -> None:
        try:
            callback()
        except Exception:
            pass

    def _safe_call(self, callback) -> None:
        self.safe_calls += 1
        try:
            callback()
        except Exception:
            pass


@pytest.fixture
def icon_dir(tmp_path: Path) -> Path:
    for filename in ICON_FILES.values():
        (tmp_path / filename).write_bytes(b"ico")
    return tmp_path


@pytest.fixture
def patched_icon(monkeypatch):
    FakeIcon.instances = []
    monkeypatch.setattr(app_mod, "TrayIcon", FakeIcon)
    monkeypatch.setattr(menu_mod.startup, "is_enabled", lambda: False)
    return FakeIcon


def make_app(
    icon_dir: Path,
    patched_icon,
    manager: FakeManager | None = None,
    config: FakeConfig | None = None,
) -> TrayApp:
    return TrayApp(manager or FakeManager(), config or FakeConfig(), icon_dir)


def find_item(items, label: str):
    for item in items:
        if item.label == label:
            return item
        if item.submenu is not None:
            found = find_item(item.submenu, label)
            if found is not None:
                return found
    return None


def test_missing_idle_icon_raises(tmp_path: Path, patched_icon) -> None:
    with pytest.raises(FileNotFoundError):
        TrayApp(FakeManager(), FakeConfig(), tmp_path)


def test_missing_other_icons_warns_and_falls_back(tmp_path: Path, patched_icon, caplog) -> None:
    (tmp_path / "idle.ico").write_bytes(b"ico")

    app = TrayApp(FakeManager(), FakeConfig(), tmp_path)

    assert app._icon_path_for(STATE_SYNCING) == tmp_path / "idle.ico"
    assert "缺少状态图标" in caplog.text


def test_compute_state_paused(icon_dir: Path, patched_icon) -> None:
    manager = FakeManager()
    manager._running = False
    app = make_app(icon_dir, patched_icon, manager)

    assert app._compute_state() == STATE_PAUSED


def test_get_current_state_exposes_compute_state(icon_dir: Path, patched_icon) -> None:
    manager = FakeManager()
    manager._running = False
    app = make_app(icon_dir, patched_icon, manager)

    assert app.get_current_state() == STATE_PAUSED


def test_compute_state_error_updates_baseline(icon_dir: Path, patched_icon) -> None:
    manager = FakeManager()
    app = make_app(icon_dir, patched_icon, manager)
    app._last_seen_failed = 0
    manager._stats.failed = 1

    assert app._compute_state() == STATE_ERROR
    assert app._last_seen_failed == 1
    assert app._compute_state() == STATE_IDLE


def test_compute_state_recent_sync(icon_dir: Path, patched_icon) -> None:
    manager = FakeManager()
    manager._stats.last_sync = now_str()
    app = make_app(icon_dir, patched_icon, manager)

    assert app._compute_state() == STATE_SYNCING


def test_compute_state_empty_last_sync_is_idle(icon_dir: Path, patched_icon) -> None:
    app = make_app(icon_dir, patched_icon)

    assert app._compute_state() == STATE_IDLE


def test_compute_state_bad_last_sync_warns(icon_dir: Path, patched_icon, caplog) -> None:
    manager = FakeManager()
    manager._stats.last_sync = "bad-format"
    app = make_app(icon_dir, patched_icon, manager)

    assert app._compute_state() == STATE_IDLE
    assert "last_sync 格式异常" in caplog.text


def test_compute_state_priority_paused_over_syncing(icon_dir: Path, patched_icon) -> None:
    manager = FakeManager()
    manager._running = False
    manager._stats.last_sync = now_str()
    app = make_app(icon_dir, patched_icon, manager)

    assert app._compute_state() == STATE_PAUSED


def test_icon_path_unknown_falls_back(icon_dir: Path, patched_icon) -> None:
    app = make_app(icon_dir, patched_icon)

    assert app._icon_path_for("unknown") == icon_dir / "idle.ico"


def test_tooltip_for_all_states_non_empty(icon_dir: Path, patched_icon) -> None:
    app = make_app(icon_dir, patched_icon)

    for state in (STATE_IDLE, STATE_SYNCING, STATE_PAUSED, STATE_ERROR):
        assert app._tooltip_for(state)


def test_repeated_run_raises(icon_dir: Path, patched_icon) -> None:
    app = make_app(icon_dir, patched_icon)

    app.run()
    with pytest.raises(RuntimeError):
        app.run()


def test_stop_is_idempotent(icon_dir: Path, patched_icon) -> None:
    app = make_app(icon_dir, patched_icon)

    app.stop()
    app.stop()


def test_poll_once_applies_only_changed_state(icon_dir: Path, patched_icon) -> None:
    app = make_app(icon_dir, patched_icon)
    icon = FakeIcon.instances[-1]

    last_state = app._poll_once(None)
    app._poll_once(last_state)

    assert icon.icons == [icon_dir / "idle.ico"]
    assert len(icon.tooltips) == 1


def test_poll_thread_is_daemon(icon_dir: Path, patched_icon) -> None:
    app = make_app(icon_dir, patched_icon)

    app._start_poll_thread()
    try:
        assert app._poll_thread is not None
        assert app._poll_thread.daemon is True
    finally:
        app.stop()


def test_poll_loop_catches_exception(monkeypatch, icon_dir: Path, patched_icon) -> None:
    monkeypatch.setattr(app_mod, "POLL_INTERVAL", 0.01)
    app = make_app(icon_dir, patched_icon)
    calls = {"count": 0}

    def fail_once(last_state):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("boom")
        app.stop()
        return STATE_IDLE

    monkeypatch.setattr(app, "_poll_once", fail_once)
    app._status_poll_loop()

    assert calls["count"] >= 2


def test_double_click_default_logs(icon_dir: Path, patched_icon, caplog) -> None:
    caplog.set_level("INFO")
    app = make_app(icon_dir, patched_icon)

    app._on_double_click()

    assert "双击触发" in caplog.text


def test_double_click_callback_uses_safe_call(icon_dir: Path, patched_icon) -> None:
    called = []
    app = TrayApp(FakeManager(), FakeConfig(), icon_dir, on_double_click=lambda: called.append(1))
    icon = FakeIcon.instances[-1]

    app._on_double_click()

    assert called == [1]
    assert icon.safe_calls == 1


def test_double_click_raising_callback_does_not_raise(icon_dir: Path, patched_icon) -> None:
    app = TrayApp(
        FakeManager(),
        FakeConfig(),
        icon_dir,
        on_double_click=lambda: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    app._on_double_click()


def test_default_menu_exposes_full_settings(icon_dir: Path, patched_icon) -> None:
    app = make_app(icon_dir, patched_icon)
    labels = [item.label for item in app._menu.items if not item.separator]

    assert labels == [
        "镜合",
        "状态：运行中",
        "暂停同步",
        "立即手动同步",
        "同步模式",
        "冲突处理",
        "删除策略",
        "同步文件夹对",
        "排除规则",
        "开机自启",
        "日志级别",
        "打开日志目录",
        "打开配置文件",
        "退出",
    ]
    assert find_item(app._menu.items, "实时自动").checked is True
    assert find_item(app._menu.items, "时间戳优先").checked is True
    assert find_item(app._menu.items, "移入回收站").checked is True
    assert find_item(app._menu.items, "INFO").checked is True


def test_toggle_sync_updates_state_and_menu(icon_dir: Path, patched_icon) -> None:
    manager = FakeManager()
    app = make_app(icon_dir, patched_icon, manager)

    app._on_toggle_sync()

    assert manager.paused == 1
    assert app.get_current_state() == STATE_PAUSED
    assert find_item(app._menu.items, "开始同步") is not None

    app._on_toggle_sync()

    assert manager.resumed == 1
    assert app.get_current_state() == STATE_IDLE
    assert find_item(app._menu.items, "暂停同步") is not None


def test_manual_sync_triggers_all_pairs(icon_dir: Path, patched_icon, tmp_path: Path) -> None:
    manager = FakeManager()
    manager._pairs = [
        FakePair("p1", tmp_path / "a", tmp_path / "b"),
        FakePair("p2", tmp_path / "c", tmp_path / "d"),
    ]
    app = make_app(icon_dir, patched_icon, manager)

    app._on_manual_sync()

    assert manager.manual_syncs == ["p1", "p2"]


def test_sync_mode_menu_sets_config_and_pauses_manual(icon_dir: Path, patched_icon) -> None:
    manager = FakeManager()
    config = FakeConfig()
    app = make_app(icon_dir, patched_icon, manager, config)

    app._on_set_sync_mode("manual")

    assert config.set_calls[-1] == ("sync.mode", "manual")
    assert manager.paused == 1
    assert find_item(app._menu.items, "手动触发").checked is True
    assert find_item(app._menu.items, "实时自动").checked is False


def test_strategy_menu_sets_config(icon_dir: Path, patched_icon) -> None:
    config = FakeConfig()
    app = make_app(icon_dir, patched_icon, config=config)

    app._on_set_conflict_strategy("ask")
    app._on_set_delete_strategy("permanent")
    app._on_set_log_level("DEBUG")

    assert ("sync.conflict_strategy", "ask") in config.set_calls
    assert ("delete.strategy", "permanent") in config.set_calls
    assert ("logging.level", "DEBUG") in config.set_calls
    assert find_item(app._menu.items, "用户选择").checked is True
    assert find_item(app._menu.items, "直接删除").checked is True
    assert find_item(app._menu.items, "DEBUG").checked is True
    assert app.manager._resolver.strategy == "ask"
    assert app.manager._syncer.delete_strategy == "permanent"


def test_manage_folder_pairs_opens_dialog_and_rebuilds_menu(monkeypatch, icon_dir: Path, patched_icon) -> None:
    manager = FakeManager()
    app = make_app(icon_dir, patched_icon, manager)
    calls = []

    class FakeDialog:
        def __init__(self, dialog_manager, **kwargs) -> None:
            calls.append(("dialog", dialog_manager))

        def show(self, on_close=None) -> None:
            calls.append("show")
            if on_close is not None:
                on_close()

    monkeypatch.setattr(menu_mod, "FolderPairDialog", FakeDialog)
    monkeypatch.setattr(app, "_rebuild_menu", lambda: calls.append("rebuild"))

    app._on_manage_folder_pairs()

    assert calls == [
        ("dialog", manager),
        "show",
        "rebuild",
    ]


def test_edit_exclude_rules_opens_dialog(monkeypatch, icon_dir: Path, patched_icon) -> None:
    config = FakeConfig()
    app = make_app(icon_dir, patched_icon, config=config)
    calls = []

    class FakeDialog:
        def __init__(self, dialog_config, **kwargs) -> None:
            calls.append(("dialog", dialog_config))

        def show(self) -> None:
            calls.append("show")

    monkeypatch.setattr(menu_mod, "ExcludeRulesDialog", FakeDialog)

    app._on_edit_exclude_rules()

    assert calls == [
        ("dialog", config),
        "show",
    ]


def test_exit_callback_stops_icon_without_hiding_from_callback(
    monkeypatch, icon_dir: Path, patched_icon
) -> None:
    app = make_app(icon_dir, patched_icon)
    icon = FakeIcon.instances[-1]

    def fail_if_called() -> None:
        raise AssertionError("TrayApp.stop must run from TrayApp.run() finally")

    monkeypatch.setattr(app, "stop", fail_if_called)
    app._on_exit()

    assert icon.stopped is True
    assert icon.hidden is False

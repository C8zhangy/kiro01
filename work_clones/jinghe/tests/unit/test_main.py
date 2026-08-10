import logging
import re
import signal
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest

import src.main as main_module
from src.main import APP_VERSION, init_app, main, parse_args, shutdown


@pytest.fixture(autouse=True)
def clean_logging() -> None:
    yield
    logging.root.handlers.clear()
    sync_logger = logging.getLogger("sync")
    sync_logger.handlers.clear()
    sync_logger.propagate = True


@pytest.fixture()
def app_paths(tmp_path, monkeypatch):
    app_dir = tmp_path / "appdata" / "镜合"
    log_dir = app_dir / "logs"
    config_path = app_dir / "config" / "app.toml"
    monkeypatch.setattr(main_module, "get_app_data_dir", lambda: app_dir)
    monkeypatch.setattr(main_module, "get_log_dir", lambda: log_dir)
    monkeypatch.setattr(main_module, "get_config_path", lambda: config_path)
    return app_dir, log_dir, config_path


@pytest.fixture()
def runtime_fakes(tmp_path: Path, monkeypatch):
    events = []
    state_path = tmp_path / "sync_state.json"
    icon_dir = tmp_path / "icons"
    runtime = SimpleNamespace(
        acquire_result=True,
        events=events,
        icon_dir=icon_dir,
        state_path=state_path,
    )

    class FakeSingleInstance:
        def acquire(self) -> bool:
            events.append("instance.acquire")
            return runtime.acquire_result

        def release(self) -> None:
            events.append("instance.release")

    class FakeState:
        def __init__(self, path: Path) -> None:
            self.path = path
            events.append(("state.init", path))

        def load(self) -> None:
            events.append("state.load")

    class FakeManager:
        def __init__(self, config, state: FakeState) -> None:
            self.config = config
            self.state = state
            events.append("manager.init")

        def start(self) -> None:
            events.append("manager.start")

        def recover(self) -> None:
            events.append("manager.recover")

        def shutdown(self, timeout: float = 3.0) -> None:
            events.append(("manager.shutdown", timeout))

    class FakeTrayApp:
        def __init__(self, manager: FakeManager, config, icon_dir: Path) -> None:
            self.manager = manager
            self.config = config
            self.icon_dir = icon_dir
            events.append(("tray.init", icon_dir))

        def run(self) -> None:
            events.append("tray.run")

    icon_dir.mkdir()
    monkeypatch.setattr(main_module, "SingleInstance", FakeSingleInstance)
    monkeypatch.setattr(main_module, "SyncState", FakeState)
    monkeypatch.setattr(main_module, "SyncManager", FakeManager)
    monkeypatch.setattr(main_module, "TrayApp", FakeTrayApp)
    monkeypatch.setattr(main_module, "shutdown", lambda config: events.append("shutdown"))
    monkeypatch.setattr(main_module, "_force_exit", lambda: events.append("force_exit"))
    monkeypatch.setattr(main_module, "get_state_path", lambda: state_path)
    monkeypatch.setattr(main_module, "get_resource_path", lambda relative: icon_dir)
    monkeypatch.setattr(
        main_module,
        "_show_already_running_message",
        lambda: events.append("already_running_message"),
    )
    return runtime


def test_parse_args_default() -> None:
    args = parse_args([])

    assert args.silent is False


def test_parse_args_silent() -> None:
    args = parse_args(["--silent"])

    assert args.silent is True


def test_init_app_creates_resources(app_paths) -> None:
    app_dir, log_dir, config_path = app_paths

    config = init_app(Namespace(silent=True))

    assert app_dir.exists()
    assert log_dir.exists()
    assert config_path.exists()
    assert config.get("sync.mode") == "auto"


def test_main_normal_exit(app_paths, runtime_fakes) -> None:
    assert main([]) == 0
    assert "manager.start" in runtime_fakes.events
    assert "manager.recover" in runtime_fakes.events
    assert "tray.run" in runtime_fakes.events
    assert ("manager.shutdown", 5.0) in runtime_fakes.events
    assert runtime_fakes.events[-2:] == ["instance.release", "force_exit"]


def test_main_silent(app_paths, runtime_fakes, capsys) -> None:
    main(["--silent"])
    captured = capsys.readouterr()

    assert captured.out == ""
    assert captured.err == ""


def test_main_shutdowns_explicitly_and_registers_signal(app_paths, runtime_fakes, monkeypatch) -> None:
    captured_signal = {}
    monkeypatch.setattr(signal, "signal", lambda sig, handler: captured_signal.update({sig: handler}))

    assert main(["--silent"]) == 0

    assert "shutdown" in runtime_fakes.events
    assert signal.SIGINT in captured_signal


def test_startup_log_contains_version_and_time(app_paths, runtime_fakes) -> None:
    _, log_dir, _ = app_paths

    main(["--silent"])
    content = (log_dir / "app.log").read_text(encoding="utf-8")

    assert f"镜合 启动 v{APP_VERSION}" in content
    assert re.search(r"启动时间 \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", content)


def test_main_already_running_shows_message_and_exits(app_paths, runtime_fakes) -> None:
    runtime_fakes.acquire_result = False

    assert main([]) == 0

    assert runtime_fakes.events == [
        "instance.acquire",
        "already_running_message",
        "instance.release",
        "force_exit",
    ]


def test_main_startup_sequence(app_paths, runtime_fakes) -> None:
    assert main(["--silent"]) == 0

    assert runtime_fakes.events == [
        "instance.acquire",
        ("state.init", runtime_fakes.state_path),
        "state.load",
        "manager.init",
        "manager.start",
        "manager.recover",
        ("tray.init", runtime_fakes.icon_dir),
        "tray.run",
        ("manager.shutdown", 5.0),
        "shutdown",
        "instance.release",
        "force_exit",
    ]


def test_shutdown_saves_and_logs_exit(app_paths) -> None:
    _, log_dir, _ = app_paths
    config = init_app(Namespace(silent=True))
    config.set("sync.mode", "manual")

    shutdown(config)
    content = (log_dir / "app.log").read_text(encoding="utf-8")

    assert "镜合 退出" in content


def test_crash_log_written(app_paths, runtime_fakes, monkeypatch) -> None:
    _, log_dir, _ = app_paths

    def fail_init(args):
        raise RuntimeError("boom")

    monkeypatch.setattr(main_module, "init_app", fail_init)

    assert main([]) == 1
    content = (log_dir / "crash.log").read_text(encoding="utf-8")
    assert re.search(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| CRASH \| 未处理异常", content)
    assert "Traceback (most recent call last):" in content
    assert "RuntimeError: boom" in content


def test_sigint_handler_exits_zero() -> None:
    with pytest.raises(SystemExit) as exc:
        main_module._handle_sigint(signal.SIGINT, None)

    assert exc.value.code == 0


def test_force_exit_uses_os_exit(monkeypatch) -> None:
    calls = []

    monkeypatch.setattr(main_module.os, "_exit", lambda code: calls.append(code))

    main_module._force_exit()

    assert calls == [0]


def test_show_already_running_message_uses_messagebox(monkeypatch) -> None:
    calls = []

    class FakeUser32:
        def MessageBoxW(self, hwnd, text, caption, flags) -> int:
            calls.append((hwnd, text, caption, flags))
            return 1

    monkeypatch.setattr(main_module.sys, "platform", "win32")
    monkeypatch.setattr(
        main_module.ctypes,
        "windll",
        SimpleNamespace(user32=FakeUser32()),
        raising=False,
    )

    main_module._show_already_running_message()

    assert calls
    assert "镜合已在运行" in calls[0][1]
    assert calls[0][2] == "镜合"

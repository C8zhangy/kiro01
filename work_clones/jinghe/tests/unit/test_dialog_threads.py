from unittest.mock import Mock

from src.gui import dialog_threads
from src.gui.dialog_threads import start_dialog_thread


def test_start_dialog_thread_runs_target_and_after_in_daemon(monkeypatch) -> None:
    calls = []

    class FakeThread:
        def __init__(self, target, name: str, daemon: bool) -> None:
            self.target = target
            self.name = name
            self.daemon = daemon

        def start(self) -> None:
            calls.append(("start", self.name, self.daemon))
            self.target()

    monkeypatch.setattr(dialog_threads.threading, "Thread", FakeThread)

    start_dialog_thread(
        "sample-dialog",
        lambda: calls.append("target"),
        Mock(),
        lambda: calls.append("after"),
    )

    assert calls == [("start", "sample-dialog", True), "target", "after"]


def test_start_dialog_thread_logs_target_exception_and_still_runs_after(monkeypatch) -> None:
    calls = []

    class FakeThread:
        def __init__(self, target, name: str, daemon: bool) -> None:
            self.target = target

        def start(self) -> None:
            self.target()

    def fail() -> None:
        calls.append("target")
        raise RuntimeError("boom")

    monkeypatch.setattr(dialog_threads.threading, "Thread", FakeThread)
    log = Mock()

    start_dialog_thread("sample-dialog", fail, log, lambda: calls.append("after"))

    assert calls == ["target", "after"]
    log.exception.assert_called_once_with("%s failed", "sample-dialog")

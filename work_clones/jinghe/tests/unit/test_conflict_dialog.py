from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

import pytest

from src.core.comparator import FileMetadata
from src.core.conflict import ConflictInfo, Resolution
from src.gui import conflict_dialog as dialog_mod
from src.gui.conflict_dialog import ConflictDialog, make_conflict_callback


class FakeTclError(Exception):
    pass


class FakeRoot:
    def __init__(self) -> None:
        self.after_calls = []

    def after(self, delay: int, callback, *args) -> None:
        self.after_calls.append((delay, callback, args))


class FakeToplevel:
    instances = []

    def __init__(self, parent=None) -> None:
        self.parent = parent
        self.title_value = ""
        self.geometry_value = ""
        self.resizable_value = None
        self.protocols = {}
        self.destroyed = False
        FakeToplevel.instances.append(self)

    def title(self, value: str) -> None:
        self.title_value = value

    def geometry(self, value: str) -> None:
        self.geometry_value = value

    def resizable(self, width: bool, height: bool) -> None:
        self.resizable_value = (width, height)

    def protocol(self, name: str, callback) -> None:
        self.protocols[name] = callback

    def destroy(self) -> None:
        self.destroyed = True


class FakeWidget:
    labels = []

    def __init__(self, *args, **kwargs) -> None:
        self.args = args
        self.kwargs = kwargs
        self.text = kwargs.get("text", "")
        if self.__class__.__name__ == "FakeLabel":
            FakeWidget.labels.append(self.text)

    def pack(self, **kwargs) -> None:
        self.pack_kwargs = kwargs


class FakeLabel(FakeWidget):
    pass


class FakeButton(FakeWidget):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.command = kwargs.get("command")


class FakeBooleanVar:
    def __init__(self, master=None, value: bool = False) -> None:
        self.value = value

    def get(self) -> bool:
        return self.value

    def set(self, value: bool) -> None:
        self.value = value


def patch_tk(monkeypatch) -> None:
    FakeWidget.labels = []
    FakeToplevel.instances = []
    monkeypatch.setattr(dialog_mod.tk, "Toplevel", lambda parent: FakeToplevel(parent))
    monkeypatch.setattr(dialog_mod.tk, "BooleanVar", FakeBooleanVar)
    monkeypatch.setattr(dialog_mod.tk, "TclError", FakeTclError)
    monkeypatch.setattr(dialog_mod.ttk, "Frame", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Label", FakeLabel)
    monkeypatch.setattr(dialog_mod.ttk, "Separator", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Button", FakeButton)
    monkeypatch.setattr(dialog_mod.ttk, "Checkbutton", FakeWidget)


def make_conflict(mtime_a: float = 1.0, mtime_b: float = 2.0) -> ConflictInfo:
    meta_a = FileMetadata("x.txt", 1024, mtime_a, False, False, 0)
    meta_b = FileMetadata("x.txt", 2_097_152, mtime_b, False, False, 0)
    return ConflictInfo(
        "x.txt",
        Path("A") / "x.txt",
        Path("B") / "x.txt",
        meta_a,
        meta_b,
        "content_diff",
    )


def test_callback_returns_cached_apply_to_all_without_after() -> None:
    root = FakeRoot()
    callback = make_conflict_callback(root)
    callback._apply_to_all_ref[0] = Resolution.KEEP_A  # type: ignore[attr-defined]

    assert callback(make_conflict()) == Resolution.KEEP_A
    assert root.after_calls == []


def test_callback_schedules_after_and_returns_queue_result() -> None:
    root = FakeRoot()

    def after(delay: int, callback, *args) -> None:
        root.after_calls.append((delay, callback, args))
        args[1].put(Resolution.KEEP_B)

    root.after = after
    callback = make_conflict_callback(root)

    assert callback(make_conflict()) == Resolution.KEEP_B
    assert root.after_calls[0][0] == 0


def test_callback_after_tcl_error_returns_skip(caplog) -> None:
    class ClosedRoot:
        def after(self, *args) -> None:
            raise dialog_mod.tk.TclError("closed")

    callback = make_conflict_callback(ClosedRoot())

    assert callback(make_conflict()) == Resolution.SKIP
    assert "GUI 已关闭" in caplog.text


def test_callback_timeout_returns_skip(monkeypatch, caplog) -> None:
    root = FakeRoot()
    monkeypatch.setattr(dialog_mod, "CONFLICT_TIMEOUT_S", 0.01)
    callback = make_conflict_callback(root)

    assert callback(make_conflict()) == Resolution.SKIP
    assert "冲突弹窗超时" in caplog.text


def test_callback_lock_allows_one_visible_dialog_at_a_time() -> None:
    root = FakeRoot()
    entered_first = threading.Event()
    results = []

    def after(delay: int, callback, *args) -> None:
        root.after_calls.append((delay, callback, args))
        entered_first.set()

    root.after = after
    callback = make_conflict_callback(root)
    t1 = threading.Thread(target=lambda: results.append(callback(make_conflict())))
    t2 = threading.Thread(target=lambda: results.append(callback(make_conflict())))

    t1.start()
    assert entered_first.wait(1)
    t2.start()
    time.sleep(0.05)
    assert len(root.after_calls) == 1
    root.after_calls[0][2][1].put(Resolution.KEEP_A)
    t1.join(1)
    while len(root.after_calls) < 2:
        time.sleep(0.01)
    root.after_calls[1][2][1].put(Resolution.KEEP_B)
    t2.join(1)

    assert results == [Resolution.KEEP_A, Resolution.KEEP_B]


def test_reset_apply_to_all_clears_cache() -> None:
    root = FakeRoot()
    callback = make_conflict_callback(root)
    callback._apply_to_all_ref[0] = Resolution.KEEP_A  # type: ignore[attr-defined]

    callback.reset_apply_to_all()  # type: ignore[attr-defined]

    assert callback._apply_to_all_ref[0] is None  # type: ignore[attr-defined]


def test_dialog_on_choice_puts_result_then_destroys(monkeypatch) -> None:
    patch_tk(monkeypatch)
    result_queue: queue.Queue[Resolution] = queue.Queue(1)
    dialog = ConflictDialog(make_conflict(), FakeRoot(), result_queue)
    dialog._window = FakeToplevel()

    dialog._on_choice(Resolution.KEEP_A)

    assert result_queue.get_nowait() == Resolution.KEEP_A
    assert dialog._window is None
    assert FakeToplevel.instances[-1].destroyed is True


def test_dialog_apply_all_updates_shared_ref(monkeypatch) -> None:
    patch_tk(monkeypatch)
    apply_ref = [None]
    dialog = ConflictDialog(make_conflict(), FakeRoot(), queue.Queue(1), apply_ref)
    dialog._window = FakeToplevel()
    dialog._apply_all_var.set(True)

    dialog._on_choice(Resolution.KEEP_B)

    assert apply_ref[0] == Resolution.KEEP_B


def test_dialog_on_skip_returns_skip(monkeypatch) -> None:
    patch_tk(monkeypatch)
    result_queue: queue.Queue[Resolution] = queue.Queue(1)
    dialog = ConflictDialog(make_conflict(), FakeRoot(), result_queue)
    dialog._window = FakeToplevel()

    dialog._on_skip()

    assert result_queue.get_nowait() == Resolution.SKIP


def test_dialog_fmt_boundaries() -> None:
    assert ConflictDialog._fmt(0) == "0 B"
    assert ConflictDialog._fmt(1024) == "1.0 KB"
    assert ConflictDialog._fmt(1_048_576) == "1.0 MB"
    assert ConflictDialog._fmt(1_073_741_824) == "1.0 GB"


def test_dialog_build_ui_handles_negative_mtime(monkeypatch) -> None:
    patch_tk(monkeypatch)
    dialog = ConflictDialog(make_conflict(-1.0, -2.0), FakeRoot(), queue.Queue(1))

    dialog.show()

    assert FakeToplevel.instances[-1].title_value == ConflictDialog.WINDOW_TITLE
    assert any("未知时间" in text for text in FakeWidget.labels)


@pytest.mark.parametrize(
    ("resolution", "expected"),
    [
        (Resolution.KEEP_A, "keep_a"),
        (Resolution.KEEP_B, "keep_b"),
        (Resolution.KEEP_BOTH, "keep_both"),
        (Resolution.SKIP, "skip"),
    ],
)
def test_resolution_values_are_stable(resolution: Resolution, expected: str) -> None:
    assert resolution.value == expected

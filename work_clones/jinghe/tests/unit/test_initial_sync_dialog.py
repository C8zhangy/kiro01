from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from src.gui import initial_sync_dialog as dialog_mod
from src.gui.initial_sync_dialog import (
    CONFIRM_DELETE_THRESHOLD,
    STRATEGY_A_TO_B,
    STRATEGY_B_TO_A,
    STRATEGY_UNION,
    InitialSyncDialog,
)


class FakeTk:
    def __init__(self) -> None:
        self.withdrawn = False
        self.destroyed = False
        self.wait_action = None

    def withdraw(self) -> None:
        self.withdrawn = True

    def wait_window(self, window) -> None:
        if self.wait_action is not None:
            self.wait_action(window)

    def destroy(self) -> None:
        self.destroyed = True


class FakeToplevel:
    instances = []

    def __init__(self, parent=None) -> None:
        self.parent = parent
        self.title_value = ""
        self.geometry_value = ""
        self.resizable_value = None
        self.transient_parent = None
        self.grabbed = False
        self.protocols = {}
        self.after_calls = []
        self.destroyed = False
        FakeToplevel.instances.append(self)

    def title(self, value: str) -> None:
        self.title_value = value

    def geometry(self, value: str) -> None:
        self.geometry_value = value

    def resizable(self, width: bool, height: bool) -> None:
        self.resizable_value = (width, height)

    def transient(self, parent) -> None:
        self.transient_parent = parent

    def grab_set(self) -> None:
        self.grabbed = True

    def protocol(self, name: str, callback) -> None:
        self.protocols[name] = callback

    def after(self, delay: int, callback, *args) -> None:
        self.after_calls.append((delay, callback, args))

    def destroy(self) -> None:
        self.destroyed = True


class FakeWidget:
    def __init__(self, *args, **kwargs) -> None:
        self.args = args
        self.kwargs = kwargs
        self.config_calls = []
        self.pack_calls = []
        self.text = kwargs.get("text", "")
        self.state = kwargs.get("state")

    def pack(self, **kwargs) -> None:
        self.pack_calls.append(kwargs)

    def config(self, **kwargs) -> None:
        self.config_calls.append(kwargs)
        if "text" in kwargs:
            self.text = kwargs["text"]
        if "state" in kwargs:
            self.state = kwargs["state"]


class FakeButton(FakeWidget):
    instances = []

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.command = kwargs.get("command")
        FakeButton.instances.append(self)


class FakeLabel(FakeWidget):
    instances = []

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        FakeLabel.instances.append(self)


class FakeStringVar:
    def __init__(self, master=None, value: str = "") -> None:
        self.master = master
        self.value = value

    def get(self) -> str:
        return self.value

    def set(self, value: str) -> None:
        self.value = value


class FakeThread:
    instances = []

    def __init__(self, target, daemon: bool) -> None:
        self.target = target
        self.daemon = daemon
        self.started = False
        FakeThread.instances.append(self)

    def start(self) -> None:
        self.started = True


def patch_tk(monkeypatch, root: FakeTk | None = None) -> FakeTk:
    FakeButton.instances = []
    FakeLabel.instances = []
    FakeThread.instances = []
    FakeToplevel.instances = []
    root = root or FakeTk()
    monkeypatch.setattr(dialog_mod.tk, "Tk", lambda: root)
    monkeypatch.setattr(dialog_mod.tk, "Toplevel", lambda parent: FakeToplevel(parent))
    monkeypatch.setattr(dialog_mod.tk, "StringVar", FakeStringVar)
    monkeypatch.setattr(dialog_mod.ttk, "Frame", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Label", FakeLabel)
    monkeypatch.setattr(dialog_mod.ttk, "Radiobutton", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Button", FakeButton)
    monkeypatch.setattr(dialog_mod.threading, "Thread", FakeThread)
    return root


def test_show_confirm_returns_strategy(monkeypatch, tmp_path: Path) -> None:
    root = patch_tk(monkeypatch)
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b", parent=root)
    root.wait_action = lambda _window: dialog._on_confirm()

    result = dialog.show()

    assert result == STRATEGY_UNION
    top = FakeToplevel.instances[-1]
    assert top.title_value == InitialSyncDialog.WINDOW_TITLE
    assert top.geometry_value == InitialSyncDialog.WINDOW_SIZE
    assert top.grabbed is True
    assert FakeThread.instances[-1].daemon is True
    assert FakeThread.instances[-1].started is True


def test_show_cancel_returns_none(monkeypatch, tmp_path: Path) -> None:
    root = patch_tk(monkeypatch)
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b", parent=root)
    root.wait_action = lambda _window: dialog._on_cancel()

    assert dialog.show() is None


def test_parent_none_creates_hidden_parent_and_destroys(monkeypatch, tmp_path: Path) -> None:
    root = patch_tk(monkeypatch)
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")

    result = dialog.show()

    assert result is None
    assert root.withdrawn is True
    assert root.destroyed is True


def test_fmt_size_boundaries() -> None:
    assert InitialSyncDialog._fmt_size(0) == "0 B"
    assert InitialSyncDialog._fmt_size(1023) == "1023 B"
    assert InitialSyncDialog._fmt_size(1024) == "1.0 KB"
    assert InitialSyncDialog._fmt_size(1_048_576) == "1.0 MB"
    assert InitialSyncDialog._fmt_size(1_073_741_824) == "1.0 GB"


def test_start_prescan_disables_button_and_sets_status(monkeypatch, tmp_path: Path) -> None:
    patch_tk(monkeypatch)
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")
    dialog._btn_start = FakeButton()
    dialog._lbl_status = FakeLabel()

    dialog._start_prescan()

    assert dialog._btn_start.state == "disabled"
    assert dialog._lbl_status.text == "正在统计文件..."
    assert FakeThread.instances[-1].daemon is True


def test_on_confirm_union_returns_without_confirmation(tmp_path: Path) -> None:
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")
    dialog._strategy_var = FakeStringVar(value=STRATEGY_UNION)
    dialog._window = FakeToplevel()

    dialog._on_confirm()

    assert dialog._result == STRATEGY_UNION
    assert dialog._window is None


def test_on_confirm_a_to_b_under_threshold_does_not_prompt(monkeypatch, tmp_path: Path) -> None:
    prompts = []
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")
    dialog._strategy_var = FakeStringVar(value=STRATEGY_A_TO_B)
    dialog._window = FakeToplevel()
    dialog._b_count = CONFIRM_DELETE_THRESHOLD
    monkeypatch.setattr(dialog_mod.messagebox, "askyesno", lambda *a, **k: prompts.append(a))

    dialog._on_confirm()

    assert prompts == []
    assert dialog._result == STRATEGY_A_TO_B


def test_on_confirm_a_to_b_prompt_yes_confirms(monkeypatch, tmp_path: Path) -> None:
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")
    dialog._strategy_var = FakeStringVar(value=STRATEGY_A_TO_B)
    dialog._window = FakeToplevel()
    dialog._b_count = 200
    monkeypatch.setattr(dialog_mod.messagebox, "askyesno", lambda *args, **kwargs: True)

    dialog._on_confirm()

    assert dialog._result == STRATEGY_A_TO_B


def test_on_confirm_a_to_b_prompt_no_keeps_window(monkeypatch, tmp_path: Path) -> None:
    window = FakeToplevel()
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")
    dialog._strategy_var = FakeStringVar(value=STRATEGY_A_TO_B)
    dialog._window = window
    dialog._b_count = 200
    monkeypatch.setattr(dialog_mod.messagebox, "askyesno", lambda *args, **kwargs: False)

    dialog._on_confirm()

    assert dialog._result is None
    assert dialog._window is window
    assert window.destroyed is False


def test_on_confirm_b_to_a_uses_a_count_confirmation(monkeypatch, tmp_path: Path) -> None:
    seen = []
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")
    dialog._strategy_var = FakeStringVar(value=STRATEGY_B_TO_A)
    dialog._window = FakeToplevel()
    dialog._a_count = 200
    monkeypatch.setattr(dialog_mod.messagebox, "askyesno", lambda *args, **kwargs: seen.append(args) or True)

    dialog._on_confirm()

    assert "A 端有 200 个文件" in seen[0][1]
    assert dialog._result == STRATEGY_B_TO_A


def test_prescan_worker_schedules_done(monkeypatch, tmp_path: Path) -> None:
    calls = []
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")
    dialog._window = FakeToplevel()
    monkeypatch.setattr(dialog, "_count_folder", lambda path: (2, 30) if path.name == "a" else (3, 40))

    dialog._prescan_worker()

    delay, callback, args = dialog._window.after_calls[-1]
    assert delay == 0
    assert callback == dialog._on_prescan_done
    assert args == (2, 30, 3, 40)


def test_prescan_worker_schedules_error(monkeypatch, tmp_path: Path) -> None:
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")
    dialog._window = FakeToplevel()
    monkeypatch.setattr(dialog, "_count_folder", lambda path: (_ for _ in ()).throw(RuntimeError("boom")))

    dialog._prescan_worker()

    delay, callback, args = dialog._window.after_calls[-1]
    assert delay == 0
    assert callback == dialog._on_prescan_error
    assert args == ()


def test_count_folder_uses_scan_iter_and_skips_dirs(monkeypatch, tmp_path: Path) -> None:
    scanned = []

    class FakeScanner:
        def __init__(self, root, exclude_filter) -> None:
            scanned.append((root, exclude_filter))

        def scan_iter(self):
            yield SimpleNamespace(is_dir=True, size=999)
            yield SimpleNamespace(is_dir=False, size=20)
            yield SimpleNamespace(is_dir=False, size=22)

    monkeypatch.setattr(dialog_mod, "FolderScanner", FakeScanner)
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")

    assert dialog._count_folder(tmp_path / "a") == (2, 42)
    assert scanned[0][0] == tmp_path / "a"


def test_on_prescan_done_updates_labels_and_enables_button(tmp_path: Path) -> None:
    dialog = InitialSyncDialog(tmp_path / "a", tmp_path / "b")
    dialog._lbl_a_info = FakeLabel()
    dialog._lbl_b_info = FakeLabel()
    dialog._lbl_status = FakeLabel()
    dialog._btn_start = FakeButton(state="disabled")

    dialog._on_prescan_done(1, 1024, 2, 1_048_576)

    assert "1 文件，1.0 KB" in dialog._lbl_a_info.text
    assert "2 文件，1.0 MB" in dialog._lbl_b_info.text
    assert dialog._lbl_status.text == ""
    assert dialog._btn_start.state == "normal"

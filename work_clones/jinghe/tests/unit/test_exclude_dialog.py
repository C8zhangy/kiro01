from __future__ import annotations

from unittest.mock import Mock

from src.gui import exclude_dialog as dialog_mod
from src.gui.exclude_dialog import (
    DEFAULT_PATTERNS,
    PROTECTED_PATTERNS,
    ExcludeRulesDialog,
)


class FakeConfig:
    def __init__(self, patterns: list[str]) -> None:
        self.patterns = patterns
        self.get_calls = []
        self.set_calls = []

    def get(self, key: str, default=None):
        self.get_calls.append((key, default))
        return list(self.patterns)

    def set(self, key: str, value) -> None:
        self.set_calls.append((key, value))


class FakeTk:
    def __init__(self) -> None:
        self.withdrawn = False
        self.destroyed = False
        self.waited = None

    def withdraw(self) -> None:
        self.withdrawn = True

    def wait_window(self, window) -> None:
        self.waited = window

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

    def destroy(self) -> None:
        self.destroyed = True

    def winfo_exists(self) -> bool:
        return False


class FakeWidget:
    def __init__(self, *args, **kwargs) -> None:
        self.args = args
        self.kwargs = kwargs
        self.config_calls = []

    def pack(self, **kwargs) -> None:
        self.pack_kwargs = kwargs

    def config(self, **kwargs) -> None:
        self.config_calls.append(kwargs)

    def set(self, *args) -> None:
        self.set_args = args


class FakeButton(FakeWidget):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.command = kwargs.get("command")


class FakeListbox(FakeWidget):
    instances = []

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.items = []
        self.selection = ()
        FakeListbox.instances.append(self)

    def insert(self, index, value: str) -> None:
        self.items.append(value)

    def delete(self, first, last=None) -> None:
        if first == 0 and last == dialog_mod.tk.END:
            self.items.clear()
            return
        self.items.pop(first)

    def curselection(self):
        return self.selection

    def yview(self, *args):
        return None


def patch_tk(monkeypatch, root: FakeTk | None = None) -> FakeTk:
    root = root or FakeTk()
    FakeToplevel.instances = []
    FakeListbox.instances = []
    monkeypatch.setattr(dialog_mod.tk, "Tk", lambda: root)
    monkeypatch.setattr(dialog_mod.tk, "Toplevel", lambda parent: FakeToplevel(parent))
    monkeypatch.setattr(dialog_mod.tk, "Listbox", FakeListbox)
    monkeypatch.setattr(dialog_mod.ttk, "Frame", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Label", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Scrollbar", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Button", FakeButton)
    # show() 通过 TkHost.schedule 调度，测试中改为同步执行
    import src.gui.dialogs as _dialogs_mod

    class _FakeHost:
        def __init__(self):
            self._root = root

        def schedule(self, fn):
            fn()

    monkeypatch.setattr(_dialogs_mod, "_get_shared_tk_host", lambda: _FakeHost())
    return root


def make_dialog(patterns: list[str] | None = None) -> tuple[ExcludeRulesDialog, FakeConfig]:
    config = FakeConfig(patterns or ["*.tmp", "*.镜合tmp"])
    return ExcludeRulesDialog(config, parent=FakeTk()), config


def test_constructor_loads_config_patterns() -> None:
    dialog, config = make_dialog(["*.tmp", "*.镜合tmp"])

    assert config.get_calls == [("exclude.patterns", [])]
    assert dialog._patterns == ["*.tmp", "*.镜合tmp"]


def test_constructor_adds_protected_pattern_if_missing() -> None:
    dialog, _config = make_dialog(["*.tmp"])

    assert dialog._patterns == ["*.tmp", "*.镜合tmp"]


def test_show_uses_modal_window_and_parent_none(monkeypatch) -> None:
    root = patch_tk(monkeypatch)
    config = FakeConfig(["*.tmp", "*.镜合tmp"])
    dialog = ExcludeRulesDialog(config)

    dialog.show()

    top = FakeToplevel.instances[-1]
    assert top.title_value == ExcludeRulesDialog.WINDOW_TITLE
    assert top.geometry_value == ExcludeRulesDialog.WINDOW_SIZE
    assert top.grabbed is True
    assert "WM_DELETE_WINDOW" in top.protocols
    assert FakeListbox.instances[-1].items == ["*.tmp", "*.镜合tmp"]


def test_show_does_not_call_transient_on_withdrawn_root(monkeypatch) -> None:
    """回归 6.4-fix：transient(withdrawn root) 会让 Toplevel 永久 withdrawn，
    导致排除规则弹窗不可见。show() 必须不再调用 transient。"""
    patch_tk(monkeypatch)
    config = FakeConfig(["*.tmp", "*.镜合tmp"])
    dialog = ExcludeRulesDialog(config)

    dialog.show()

    top = FakeToplevel.instances[-1]
    assert top.transient_parent is None, (
        "transient(root) 在 TkHost 隐藏 root 下会让 Toplevel 永远 withdrawn，"
        "禁止重新引入"
    )


def test_show_continues_when_grab_fails(monkeypatch, caplog) -> None:
    root = patch_tk(monkeypatch)
    config = FakeConfig(["*.tmp", "*.镜合tmp"])
    dialog = ExcludeRulesDialog(config)

    def fail_grab() -> None:
        raise dialog_mod.tk.TclError("another application has grab")

    monkeypatch.setattr(
        dialog_mod.tk,
        "Toplevel",
        lambda parent: _make_failing_grab_top(parent, fail_grab),
    )
    caplog.set_level("WARNING")

    dialog.show()

    assert "排除规则弹窗无法 grab" in caplog.text


def _make_failing_grab_top(parent, fail_grab):
    top = FakeToplevel(parent)
    top.grab_set = fail_grab
    return top


def test_add_valid_pattern(monkeypatch) -> None:
    dialog, _config = make_dialog()
    dialog._window = FakeToplevel()
    dialog._listbox = FakeListbox()
    monkeypatch.setattr(dialog_mod.simpledialog, "askstring", lambda *args, **kwargs: "*.log")

    dialog._on_add()

    assert "*.log" in dialog._patterns
    assert "*.log" in dialog._listbox.items


def test_add_cancel_keeps_patterns(monkeypatch) -> None:
    dialog, _config = make_dialog()
    before = list(dialog._patterns)
    monkeypatch.setattr(dialog_mod.simpledialog, "askstring", lambda *args, **kwargs: None)

    dialog._on_add()

    assert dialog._patterns == before


def test_add_empty_pattern_warns(monkeypatch) -> None:
    dialog, _config = make_dialog()
    warnings = []
    monkeypatch.setattr(dialog_mod.simpledialog, "askstring", lambda *args, **kwargs: "   ")
    monkeypatch.setattr(dialog_mod.messagebox, "showwarning", lambda *args, **kwargs: warnings.append(args))

    dialog._on_add()

    assert warnings[0][0] == "无效"
    assert dialog._patterns == ["*.tmp", "*.镜合tmp"]


def test_add_duplicate_is_case_insensitive(monkeypatch) -> None:
    dialog, _config = make_dialog()
    warnings = []
    monkeypatch.setattr(dialog_mod.simpledialog, "askstring", lambda *args, **kwargs: "*.TMP")
    monkeypatch.setattr(dialog_mod.messagebox, "showwarning", lambda *args, **kwargs: warnings.append(args))

    dialog._on_add()

    assert warnings[0][0] == "重复"
    assert dialog._patterns == ["*.tmp", "*.镜合tmp"]


def test_add_nul_pattern_warns(monkeypatch) -> None:
    dialog, _config = make_dialog()
    warnings = []
    monkeypatch.setattr(dialog_mod.simpledialog, "askstring", lambda *args, **kwargs: "bad\x00name")
    monkeypatch.setattr(dialog_mod.messagebox, "showwarning", lambda *args, **kwargs: warnings.append(args))

    dialog._on_add()

    assert warnings[0][0] == "无效"


def test_delete_selected_regular_pattern() -> None:
    dialog, _config = make_dialog(["*.tmp", "*.log", "*.镜合tmp"])
    listbox = FakeListbox()
    listbox.items = list(dialog._patterns)
    listbox.selection = (1,)
    dialog._listbox = listbox

    dialog._on_delete()

    assert "*.log" not in dialog._patterns
    assert "*.log" not in listbox.items


def test_delete_protected_pattern_warns(monkeypatch) -> None:
    dialog, _config = make_dialog(["*.tmp", "*.镜合tmp"])
    listbox = FakeListbox()
    listbox.items = list(dialog._patterns)
    listbox.selection = (1,)
    dialog._listbox = listbox
    warnings = []
    monkeypatch.setattr(dialog_mod.messagebox, "showwarning", lambda *args, **kwargs: warnings.append(args))

    dialog._on_delete()

    assert warnings[0][0] == "不可删除"
    assert PROTECTED_PATTERNS[0] in dialog._patterns


def test_delete_without_selection_is_noop() -> None:
    dialog, _config = make_dialog()
    before = list(dialog._patterns)
    dialog._listbox = FakeListbox()

    dialog._on_delete()

    assert dialog._patterns == before


def test_reset_confirm_replaces_with_default(monkeypatch) -> None:
    dialog, _config = make_dialog(["custom", "*.镜合tmp"])
    dialog._listbox = FakeListbox()
    monkeypatch.setattr(dialog_mod.messagebox, "askyesno", lambda *args, **kwargs: True)

    dialog._on_reset()

    assert dialog._patterns == DEFAULT_PATTERNS
    assert dialog._listbox.items == DEFAULT_PATTERNS


def test_reset_cancel_keeps_current(monkeypatch) -> None:
    dialog, _config = make_dialog(["custom", "*.镜合tmp"])
    monkeypatch.setattr(dialog_mod.messagebox, "askyesno", lambda *args, **kwargs: False)

    dialog._on_reset()

    assert dialog._patterns == ["custom", "*.镜合tmp"]


def test_confirm_sets_config_with_protected_pattern() -> None:
    dialog, config = make_dialog(["*.tmp"])
    dialog._window = FakeToplevel()
    dialog._patterns = ["*.log"]

    dialog._on_confirm()

    assert config.set_calls == [("exclude.patterns", ["*.log", "*.镜合tmp"])]
    assert dialog._window is None


def test_cancel_does_not_set_config() -> None:
    dialog, config = make_dialog()
    dialog._window = FakeToplevel()

    dialog._on_cancel()

    assert config.set_calls == []


def test_logger_called_on_confirm(monkeypatch) -> None:
    dialog, _config = make_dialog()
    dialog._window = FakeToplevel()
    logger = Mock()
    dialog._log = logger

    dialog._on_confirm()

    logger.info.assert_called_once()

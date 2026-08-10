from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from src.gui import dialogs as dialog_mod
from src.gui.dialogs import FolderPairDialog
from src.manager import SyncPair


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
    def __init__(self, parent=None) -> None:
        self.parent = parent
        self.title_value = ""
        self.geometry_value = ""
        self.resizable_value = None
        self.transient_parent = None
        self.grabbed = False
        self.protocols = {}
        self.destroyed = False
        self.attribute_calls = []
        self.after_calls = []
        self.deiconified = False
        self.lift_count = 0
        self.focused = False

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

    def attributes(self, *args) -> None:
        self.attribute_calls.append(args)

    def after(self, delay_ms: int, callback) -> None:
        self.after_calls.append((delay_ms, callback))

    def deiconify(self) -> None:
        self.deiconified = True

    def lift(self) -> None:
        self.lift_count += 1

    def focus_force(self) -> None:
        self.focused = True

    def destroy(self) -> None:
        self.destroyed = True

    def winfo_exists(self) -> bool:
        return False


class FakeWidget:
    def __init__(self, *args, **kwargs) -> None:
        self.args = args
        self.kwargs = kwargs
        self.packed = []

    def pack(self, **kwargs) -> None:
        self.packed.append(kwargs)

    def set(self, *args) -> None:
        self.last_set = args


class FakeTreeview(FakeWidget):
    instances = []

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.items = {}
        self.columns = {}
        self.headings = {}
        self.focus_id = ""
        self.selection_ids = ()
        self.identified_column = "#1"
        self.bound = {}
        FakeTreeview.instances.append(self)

    def heading(self, column: str, text: str) -> None:
        self.headings[column] = text

    def column(self, column: str, **kwargs) -> None:
        self.columns[column] = kwargs

    def insert(self, parent: str, index: str, iid: str, values) -> None:
        self.items[iid] = {"values": values}

    def configure(self, **kwargs) -> None:
        self.config = kwargs

    def bind(self, event: str, callback) -> None:
        self.bound[event] = callback

    def yview(self, *args):
        return None

    def selection(self):
        return self.selection_ids

    def focus(self):
        return self.focus_id

    def identify_column(self, x: int) -> str:
        return self.identified_column

    def identify_row(self, y: int) -> str:
        return getattr(self, "identified_row", self.focus_id)

    def set(self, item_id: str, column: str, value: str) -> None:
        values = list(self.items[item_id]["values"])
        values[0] = value
        self.items[item_id]["values"] = tuple(values)

    def item(self, item_id: str, values=None, tags=None) -> None:
        if values is not None:
            self.items[item_id]["values"] = values
        if tags is not None:
            self.items[item_id]["tags"] = tags

    def delete(self, item_id: str) -> None:
        self.items.pop(item_id, None)


class FakeButton(FakeWidget):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.command = kwargs.get("command")


def make_manager(pairs=None) -> Mock:
    manager = Mock()
    manager.get_pairs.return_value = pairs or []
    manager.add_pair.return_value = "new-id"
    return manager


def test_validate_pair_rejects_same_directory(tmp_path: Path) -> None:
    folder = tmp_path / "same"
    folder.mkdir()

    assert FolderPairDialog.validate_pair(folder, folder / ".") is not None


def test_validate_pair_rejects_nested_directories(tmp_path: Path) -> None:
    parent = tmp_path / "parent"
    child = parent / "child"
    child.mkdir(parents=True)

    assert FolderPairDialog.validate_pair(child, parent) is not None
    assert FolderPairDialog.validate_pair(parent, child) is not None


def test_validate_pair_rejects_missing_directory(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()

    assert FolderPairDialog.validate_pair(folder, tmp_path / "missing") is not None


def test_validate_pair_accepts_valid_sibling_directories(tmp_path: Path) -> None:
    folder_a = tmp_path / "Work"
    folder_b = tmp_path / "Workshop"
    folder_a.mkdir()
    folder_b.mkdir()

    assert FolderPairDialog.validate_pair(folder_a, folder_b) is None


def test_constructor_loads_pairs_once() -> None:
    pair = SyncPair("p1", Path("a"), Path("b"), False, True)
    manager = make_manager([pair])

    dialog = FolderPairDialog(manager, parent=FakeTk())

    manager.get_pairs.assert_called_once_with()
    assert dialog._rows["p1"].enabled is False


def _sync_thread(monkeypatch, mod) -> None:
    """将 TkHost.schedule 替换为同步执行器，让 show() 在测试中立即执行。"""
    class _FakeHost:
        def __init__(self):
            self._root = None  # 由 monkeypatch 的 tk.Tk mock 提供

        def schedule(self, fn):
            # 在调用前先设置 _root，让 _open_in_tk_thread 能拿到
            import src.gui.dialogs as _d
            self._root = _d.tk.Tk()
            fn()

    fake_host = _FakeHost()
    monkeypatch.setattr(mod, "_get_shared_tk_host", lambda: fake_host)


def test_show_uses_modal_window_and_hidden_temp_parent(monkeypatch) -> None:
    root = FakeTk()
    top = FakeToplevel(root)
    pair = SyncPair("p1", Path("."), Path(".."), True, False)
    manager = make_manager([pair])
    FakeTreeview.instances = []
    _sync_thread(monkeypatch, dialog_mod)
    monkeypatch.setattr(dialog_mod.tk, "Tk", lambda: root)
    monkeypatch.setattr(dialog_mod.tk, "Toplevel", lambda parent: top)
    monkeypatch.setattr(dialog_mod.ttk, "Frame", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Button", FakeButton)
    monkeypatch.setattr(dialog_mod.ttk, "Scrollbar", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Treeview", FakeTreeview)

    dialog = FolderPairDialog(manager)
    dialog.show()

    assert top.title_value == FolderPairDialog.WINDOW_TITLE
    assert top.geometry_value == FolderPairDialog.WINDOW_SIZE
    assert top.grabbed is True
    assert ("-topmost", True) in top.attribute_calls
    assert top.after_calls[0][0] == 200
    assert top.deiconified is True
    assert top.lift_count >= 2
    assert top.focused is True
    assert "WM_DELETE_WINDOW" in top.protocols
    assert FakeTreeview.instances[-1].items["p1"]["values"][0] == "🟢 自动"


def test_show_continues_when_grab_fails(monkeypatch, caplog) -> None:
    root = FakeTk()
    top = FakeToplevel(root)
    manager = make_manager()
    FakeTreeview.instances = []

    def fail_grab() -> None:
        raise dialog_mod.tk.TclError("another application has grab")

    top.grab_set = fail_grab
    _sync_thread(monkeypatch, dialog_mod)
    monkeypatch.setattr(dialog_mod.tk, "Tk", lambda: root)
    monkeypatch.setattr(dialog_mod.tk, "Toplevel", lambda parent: top)
    monkeypatch.setattr(dialog_mod.ttk, "Frame", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Button", FakeButton)
    monkeypatch.setattr(dialog_mod.ttk, "Scrollbar", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Treeview", FakeTreeview)
    caplog.set_level("WARNING")

    dialog = FolderPairDialog(manager)
    dialog.show()

    assert ("-topmost", True) in top.attribute_calls
    assert top.focused is True
    assert "文件夹对管理弹窗无法 grab" in caplog.text


def test_show_does_not_call_transient_on_withdrawn_root(monkeypatch) -> None:
    """回归 6.4-fix：transient(withdrawn root) 会让 Toplevel 永久 withdrawn，
    导致管理文件夹对弹窗不可见。show() 必须不再调用 transient。"""
    root = FakeTk()
    top = FakeToplevel(root)
    manager = make_manager()
    FakeTreeview.instances = []
    _sync_thread(monkeypatch, dialog_mod)
    monkeypatch.setattr(dialog_mod.tk, "Tk", lambda: root)
    monkeypatch.setattr(dialog_mod.tk, "Toplevel", lambda parent: top)
    monkeypatch.setattr(dialog_mod.ttk, "Frame", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Button", FakeButton)
    monkeypatch.setattr(dialog_mod.ttk, "Scrollbar", FakeWidget)
    monkeypatch.setattr(dialog_mod.ttk, "Treeview", FakeTreeview)

    dialog = FolderPairDialog(manager)
    dialog.show()

    assert top.transient_parent is None, (
        "transient(root) 在 TkHost 隐藏 root 下会让 Toplevel 永远 withdrawn，"
        "禁止重新引入"
    )


def test_cancel_clears_pending_without_manager_calls(tmp_path: Path) -> None:
    manager = make_manager()
    dialog = FolderPairDialog(manager, parent=FakeTk())
    dialog._window = FakeToplevel()
    dialog._pending_add.append((tmp_path / "a", tmp_path / "b"))
    dialog._pending_remove.append("p1")

    dialog._on_cancel()

    manager.add_pair.assert_not_called()
    manager.remove_pair.assert_not_called()
    assert dialog._pending_add == []
    assert dialog._pending_remove == []


def test_confirm_applies_remove_then_add(tmp_path: Path) -> None:
    manager = make_manager()
    dialog = FolderPairDialog(manager, parent=FakeTk())
    dialog._window = FakeToplevel()
    folder_a = tmp_path / "a"
    folder_b = tmp_path / "b"
    dialog._pending_remove.extend(["old"])
    dialog._pending_add.append((folder_a, folder_b))

    dialog._on_confirm()

    manager.remove_pair.assert_called_once_with("old")
    manager.add_pair.assert_called_once_with(folder_a, folder_b, sync_mode="manual")
    assert dialog._window is None


def test_confirm_value_error_shows_message_and_keeps_window(tmp_path: Path, monkeypatch) -> None:
    manager = make_manager()
    manager.add_pair.side_effect = ValueError("bad pair")
    dialog = FolderPairDialog(manager, parent=FakeTk())
    dialog._window = FakeToplevel()
    messages = []
    dialog._pending_add.append((tmp_path / "a", tmp_path / "b"))
    monkeypatch.setattr(dialog_mod.messagebox, "showerror", lambda *args, **kwargs: messages.append(args))

    dialog._on_confirm()

    assert messages == [("新增失败", "bad pair")]
    assert isinstance(dialog._window, FakeToplevel)
    assert dialog._window.destroyed is False


def test_add_cancelled_directory_selection_does_not_add(monkeypatch) -> None:
    manager = make_manager()
    dialog = FolderPairDialog(manager, parent=FakeTk())
    dialog._window = FakeToplevel()
    dialog._tree = FakeTreeview()
    monkeypatch.setattr(dialog_mod.filedialog, "askdirectory", lambda **kwargs: "")

    dialog._on_add()

    assert dialog._pending_add == []
    assert dialog._tree.items == {}


def test_add_valid_pair_updates_tree_without_manager_call(tmp_path: Path, monkeypatch) -> None:
    folder_a = tmp_path / "a"
    folder_b = tmp_path / "b"
    folder_a.mkdir()
    folder_b.mkdir()
    answers = iter([str(folder_a), str(folder_b)])
    manager = make_manager()
    dialog = FolderPairDialog(manager, parent=FakeTk())
    dialog._window = FakeToplevel()
    dialog._tree = FakeTreeview()
    monkeypatch.setattr(dialog_mod.filedialog, "askdirectory", lambda **kwargs: next(answers))

    dialog._on_add()

    manager.add_pair.assert_not_called()
    assert dialog._pending_add == [(folder_a.resolve(), folder_b.resolve())]
    assert dialog._tree.items["new-1"]["values"][0] == "🟡 手动"


def test_click_mode_column_cycles_sync_mode() -> None:
    pair = SyncPair("p1", Path("a"), Path("b"), True, False, "auto")
    manager = make_manager([pair])
    manager.set_sync_mode = MagicMock()
    dialog = FolderPairDialog(manager, parent=FakeTk())
    tree = FakeTreeview()
    row = dialog._rows["p1"]
    tree.insert("", "end", iid="p1", values=dialog._row_values(row))
    tree.focus_id = "p1"
    tree.identified_column = "#1"
    tree.identified_row = "p1"
    dialog._tree = tree

    # 模拟点击模式列：auto -> manual
    dialog._on_tree_click(SimpleNamespace(x=5, y=5))

    assert dialog._rows["p1"].sync_mode == "manual"
    assert tree.items["p1"]["values"][0] == "🟡 手动"


def test_edit_existing_pair_stages_remove_and_add(tmp_path: Path, monkeypatch) -> None:
    old_a = tmp_path / "old-a"
    old_b = tmp_path / "old-b"
    new_a = tmp_path / "new-a"
    new_b = tmp_path / "new-b"
    for path in (old_a, old_b, new_a, new_b):
        path.mkdir()
    pair = SyncPair("p1", old_a, old_b, True, False)
    answers = iter([str(new_a), str(new_b)])
    dialog = FolderPairDialog(make_manager([pair]), parent=FakeTk())
    tree = FakeTreeview()
    tree.insert("", "end", iid="p1", values=dialog._row_values(dialog._rows["p1"]))
    tree.selection_ids = ("p1",)
    dialog._tree = tree
    dialog._window = FakeToplevel()
    monkeypatch.setattr(dialog_mod.filedialog, "askdirectory", lambda **kwargs: next(answers))

    dialog._on_edit()

    assert dialog._pending_remove == ["p1"]
    assert dialog._pending_add == [(new_a.resolve(), new_b.resolve())]
    assert str(new_a.resolve()) in tree.items["p1"]["values"]


def test_delete_selected_row_requires_confirmation(monkeypatch) -> None:
    pair = SyncPair("p1", Path("a"), Path("b"), True, False)
    dialog = FolderPairDialog(make_manager([pair]), parent=FakeTk())
    tree = FakeTreeview()
    tree.insert("", "end", iid="p1", values=dialog._row_values(dialog._rows["p1"]))
    tree.selection_ids = ("p1",)
    dialog._tree = tree
    dialog._window = FakeToplevel()
    monkeypatch.setattr(dialog_mod.messagebox, "askyesno", lambda *args, **kwargs: True)

    dialog._on_delete()

    assert dialog._pending_remove == ["p1"]
    assert "p1" not in tree.items

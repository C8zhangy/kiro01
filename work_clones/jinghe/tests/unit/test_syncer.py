import os
import sys
from pathlib import Path
from threading import Event
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.core import syncer as syncer_module  # noqa: E402
from src.core.syncer import Syncer  # noqa: E402
from src.utils.paths import to_long_path  # noqa: E402
def test_copy_basic(tmp_path: Path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("hello")
    dst = tmp_path / "b.txt"
    r = Syncer().copy_file(src, dst)
    assert r.success
    assert r.bytes_copied == 5
    assert dst.read_text() == "hello"
    assert not (tmp_path / "b.txt.镜合tmp").exists()
def test_copy_creates_parent(tmp_path: Path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("x")
    dst = tmp_path / "sub" / "deep" / "b.txt"
    r = Syncer().copy_file(src, dst)
    assert r.success
    assert dst.exists()
def test_copy_uses_tmp_until_replace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "a.txt"
    src.write_text("x")
    dst = tmp_path / "b.txt"
    real_replace = os.replace
    def tracking_replace(src_path: str, dst_path: str) -> None:
        assert (tmp_path / "b.txt.镜合tmp").exists()
        assert not dst.exists()
        real_replace(src_path, dst_path)
    monkeypatch.setattr(os, "replace", tracking_replace)
    r = Syncer().copy_file(src, dst)
    assert r.success
    assert dst.exists()
def test_copy_stoppable(tmp_path: Path) -> None:
    src = tmp_path / "big.bin"
    src.write_bytes(b"x" * (10 * 1024 * 1024))
    stop = Event()
    stop.set()
    r = Syncer(chunk_size=1024).copy_file(src, tmp_path / "dst.bin", stop_flag=stop)
    assert r.partial
    assert r.offset == 0
    assert (tmp_path / "dst.bin.镜合tmp").exists()
    assert not (tmp_path / "dst.bin").exists()
def test_delete_permanent(tmp_path: Path) -> None:
    p = tmp_path / "x.txt"
    p.write_text("x")
    r = Syncer(delete_strategy="permanent").delete_file(p)
    assert r.success
    assert not p.exists()
def test_delete_recycle_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "x.txt"
    p.write_text("x")
    def fake_send2trash(path: str) -> None:
        os.unlink(path)
    monkeypatch.setattr(syncer_module, "_send2trash", fake_send2trash)
    r = Syncer(delete_strategy="recycle").delete_file(p)
    assert r.success
    assert not p.exists()
def test_delete_recycle_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "x.txt"
    p.write_text("x")
    def failing_send2trash(path: str) -> None:
        raise OSError("no trash")
    monkeypatch.setattr(syncer_module, "_send2trash", failing_send2trash)
    r = Syncer(delete_strategy="recycle").delete_file(p)
    assert r.success
    assert not p.exists()
def test_delete_readonly(tmp_path: Path) -> None:
    p = tmp_path / "readonly.txt"
    p.write_text("x")
    p.chmod(0o400)
    r = Syncer(delete_strategy="permanent").delete_file(p)
    assert r.success
    assert not p.exists()
def test_delete_permission_error_is_result(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "locked.txt"
    p.write_text("x")
    def blocked_unlink(path: str) -> None:
        raise PermissionError("locked")
    monkeypatch.setattr(os, "unlink", blocked_unlink)
    r = Syncer(delete_strategy="permanent").delete_file(p)
    assert not r.success
    assert isinstance(r.error, PermissionError)
def test_rename(tmp_path: Path) -> None:
    src = tmp_path / "old.txt"
    src.write_text("hello")
    dst = tmp_path / "new.txt"
    r = Syncer().rename(src, dst)
    assert r.success
    assert not src.exists()
    assert dst.read_text() == "hello"
def test_make_dir_nested(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "c"
    r = Syncer().make_dir(target)
    assert r.success
    assert target.is_dir()
def test_make_dir_existing(tmp_path: Path) -> None:
    target = tmp_path / "exists"
    target.mkdir()
    r = Syncer().make_dir(target)
    assert r.success
    assert target.is_dir()
def test_remove_empty_dir(tmp_path: Path) -> None:
    d = tmp_path / "empty"
    d.mkdir()
    r = Syncer(delete_strategy="permanent").remove_dir(d)
    assert r.success
    assert not d.exists()
def test_remove_recursive_dir_permanent(tmp_path: Path) -> None:
    d = tmp_path / "parent"
    d.mkdir()
    (d / "child.txt").write_text("x")
    r = Syncer(delete_strategy="permanent").remove_dir(d, recursive=True)
    assert r.success
    assert not d.exists()
def test_copy_src_missing(tmp_path: Path) -> None:
    r = Syncer().copy_file(tmp_path / "nope.txt", tmp_path / "dst.txt")
    assert not r.success
    assert isinstance(r.error, FileNotFoundError)
def test_copy_long_path(tmp_path: Path) -> None:
    deep = tmp_path
    for i in range(15):
        deep = deep / ("long_dir_name_" + str(i) * 10)
    src = tmp_path / "src.txt"
    src.write_text("ok")
    dst = deep / "x.txt"
    r = Syncer().copy_file(src, dst)
    assert r.success
    with open(to_long_path(dst), encoding="utf-8") as copied:
        assert copied.read() == "ok"
def test_resume_basic(tmp_path: Path) -> None:
    src = tmp_path / "big.bin"
    src.write_bytes(b"x" * (10 * 1024 * 1024))
    syncer = Syncer(chunk_size=1024 * 1024)
    class StopAfterFirstChunk:
        def __init__(self) -> None:
            self.calls = 0
        def is_set(self) -> bool:
            self.calls += 1
            return self.calls >= 2
    stop = StopAfterFirstChunk()
    r1 = syncer.copy_file(src, tmp_path / "dst.bin", stop_flag=stop)
    assert r1.partial
    tmp_file = tmp_path / "dst.bin.镜合tmp"
    assert tmp_file.exists()
    assert 0 < tmp_file.stat().st_size < 10 * 1024 * 1024
    r2 = syncer.copy_file(src, tmp_path / "dst.bin", resume=True)
    assert r2.success
    assert (tmp_path / "dst.bin").read_bytes() == src.read_bytes()
    assert not tmp_file.exists()
def test_resume_invalid_tmp(tmp_path: Path) -> None:
    src = tmp_path / "small.txt"
    src.write_text("hello")
    tmp_file = tmp_path / "dst.txt.镜合tmp"
    tmp_file.write_bytes(b"x" * 100)
    r = Syncer().copy_file(src, tmp_path / "dst.txt", resume=True)
    assert r.success
    assert (tmp_path / "dst.txt").read_text() == "hello"
def test_resume_false(tmp_path: Path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("hello")
    tmp_file = tmp_path / "b.txt.镜合tmp"
    tmp_file.write_bytes(b"partial")
    r = Syncer().copy_file(src, tmp_path / "b.txt", resume=False)
    assert r.success
    assert (tmp_path / "b.txt").read_text() == "hello"
    assert not tmp_file.exists()
def test_attrs_preserved(tmp_path: Path) -> None:
    pytest.importorskip("win32api")
    import win32api
    import win32con
    src = tmp_path / "hidden.txt"
    src.write_text("x")
    win32api.SetFileAttributes(str(src), win32con.FILE_ATTRIBUTE_HIDDEN)
    try:
        r = Syncer().copy_file(src, tmp_path / "dst.txt")
        attrs = win32api.GetFileAttributes(str(tmp_path / "dst.txt"))
        assert r.success
        assert attrs & win32con.FILE_ATTRIBUTE_HIDDEN
    finally:
        win32api.SetFileAttributes(str(src), win32con.FILE_ATTRIBUTE_NORMAL)
def test_creation_time_preserved(tmp_path: Path) -> None:
    pywintypes = pytest.importorskip("pywintypes")
    win32con = pytest.importorskip("win32con")
    win32file = pytest.importorskip("win32file")
    src = tmp_path / "created.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("x")
    creation = pywintypes.Time(946684800)
    handle = win32file.CreateFile(str(src), win32con.GENERIC_WRITE, 7, None, win32con.OPEN_EXISTING, 0, None)
    try:
        win32file.SetFileTime(handle, creation, None, None)
    finally:
        handle.Close()
    r = Syncer().copy_file(src, dst)
    assert r.success
    assert abs(os.path.getctime(src) - os.path.getctime(dst)) <= 1
def test_copy_symlink(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "link"
    dst = tmp_path / "dst_link"
    target = tmp_path / "target.txt"
    calls: list[tuple[str, str, bool]] = []
    real_isdir = os.path.isdir
    monkeypatch.setattr(os, "readlink", lambda path: str(target))
    monkeypatch.setattr(
        os.path,
        "isdir",
        lambda path: False if str(path).endswith("link") else real_isdir(path),
    )
    def fake_symlink(link_target: str, link_path: str, target_is_directory: bool) -> None:
        calls.append((link_target, link_path, target_is_directory))
    monkeypatch.setattr(os, "symlink", fake_symlink)
    r = Syncer().copy_symlink(src, dst)
    assert r.success
    assert calls == [(str(target), to_long_path(dst), False)]
def test_verify_pass(tmp_path: Path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("hello")
    dst = tmp_path / "b.txt"
    Syncer().copy_file(src, dst)
    assert Syncer()._verify(src, dst)
def test_verify_size_diff(tmp_path: Path) -> None:
    src = tmp_path / "a.txt"
    dst = tmp_path / "b.txt"
    src.write_text("hello")
    dst.write_text("hell")
    assert not Syncer()._verify(src, dst)
def test_no_pywin32_graceful(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(syncer_module, "HAS_WIN32", False)
    src = tmp_path / "a.txt"
    src.write_text("hello")
    r = Syncer().copy_file(src, tmp_path / "b.txt")
    assert r.success

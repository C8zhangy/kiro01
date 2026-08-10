import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.comparator import FileMetadata, FolderScanner  # noqa: E402
from src.core.filter import ExcludeFilter  # noqa: E402


def test_scan_basic(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("hello")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("world")

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    result = scanner.scan()

    assert "a.txt" in result
    assert "sub/b.txt" in result
    assert "sub" in result
    assert result["sub"].is_dir is True
    assert result["a.txt"].is_dir is False
    assert result["a.txt"].size == 5


def test_scan_100_files_and_10_directories(tmp_path: Path) -> None:
    for i in range(100):
        (tmp_path / f"file-{i}.txt").write_text("x")
    for i in range(10):
        (tmp_path / f"dir-{i}").mkdir()

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    result = scanner.scan()

    assert len(result) == 110


def test_scan_excluded(tmp_path: Path) -> None:
    (tmp_path / "keep.txt").write_text("x")
    (tmp_path / "skip.tmp").write_text("x")

    scanner = FolderScanner(tmp_path, ExcludeFilter(["*.tmp"]))
    result = scanner.scan()

    assert "keep.txt" in result
    assert "skip.tmp" not in result


def test_scan_posix_separator(tmp_path: Path) -> None:
    (tmp_path / "deep").mkdir()
    (tmp_path / "deep" / "nested").mkdir()
    (tmp_path / "deep" / "nested" / "file.txt").write_text("x")

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    result = scanner.scan()

    assert "deep/nested/file.txt" in result
    assert "\\" not in "deep/nested/file.txt"


def test_scan_root_not_found(tmp_path: Path) -> None:
    scanner = FolderScanner(tmp_path / "nonexist", ExcludeFilter([]))

    with pytest.raises(FileNotFoundError):
        scanner.scan()


def test_scan_iter_matches_scan(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "b.txt").write_text("y")

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    scan_result = scanner.scan()
    iter_result = {m.rel_path: m for m in scanner.scan_iter()}

    assert scan_result == iter_result


def test_scan_metadata_values(tmp_path: Path) -> None:
    file_path = tmp_path / "test.txt"
    file_path.write_text("hello world")

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    result = scanner.scan()

    meta = result["test.txt"]
    assert meta.size == 11
    assert meta.mtime > 0
    assert meta.is_dir is False
    assert meta.is_symlink is False


def test_scan_directory_excluded(tmp_path: Path) -> None:
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "mod.pyc").write_bytes(b"x")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x")

    scanner = FolderScanner(tmp_path, ExcludeFilter(["__pycache__/"]))
    result = scanner.scan()

    assert "src/app.py" in result
    assert "__pycache__/mod.pyc" not in result
    assert "__pycache__" not in result


def test_file_metadata_is_frozen_and_slotted() -> None:
    meta = FileMetadata("a.txt", 1, 2.0, False, False, 0)

    assert FileMetadata.__slots__ == (
        "rel_path",
        "size",
        "mtime",
        "is_dir",
        "is_symlink",
        "attributes",
    )
    with pytest.raises(Exception):
        meta.size = 2  # type: ignore[misc]


def test_hidden_file_attributes_scanned(tmp_path: Path) -> None:
    hidden_file = tmp_path / "hidden.txt"
    hidden_file.write_text("x")
    if os.name == "nt":
        os.system(f'attrib +h "{hidden_file}"')

    try:
        scanner = FolderScanner(tmp_path, ExcludeFilter([]))
        meta = scanner.scan()["hidden.txt"]

        if os.name == "nt":
            assert meta.attributes & 0x2
        else:
            assert meta.attributes == 0
    finally:
        if os.name == "nt":
            os.system(f'attrib -h "{hidden_file}"')


def test_symlink_is_identified_and_not_followed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "target"
    target.mkdir()
    stat_result = target.stat()

    class FakeEntry:
        path = str(tmp_path / "link")

        def stat(self, follow_symlinks: bool = True) -> os.stat_result:
            return stat_result

        def is_symlink(self) -> bool:
            return True

        def is_dir(self, follow_symlinks: bool = True) -> bool:
            return False

    class FakeScandir:
        def __enter__(self) -> list[FakeEntry]:
            return [FakeEntry()]

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(os, "scandir", lambda path: FakeScandir())

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    result = scanner.scan()

    assert result["link"].is_symlink is True
    assert "link/inside.txt" not in result


def test_permission_error_is_skipped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    (tmp_path / "keep.txt").write_text("x")
    real_scandir = os.scandir

    def fake_scandir(path: Path) -> object:
        if Path(path) == blocked:
            raise PermissionError("blocked")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", fake_scandir)
    scanner = FolderScanner(tmp_path, ExcludeFilter([]))

    with caplog.at_level("WARNING"):
        result = scanner.scan()

    assert "blocked" in result
    assert "keep.txt" in result
    assert "跳过无权限目录" in caplog.text

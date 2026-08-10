import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.comparator import Comparator, DiffResult, FileMetadata  # noqa: E402


def meta(
    rel_path: str = "x",
    size: int = 100,
    mtime: float = 1000.0,
    is_dir: bool = False,
) -> FileMetadata:
    return FileMetadata(rel_path, size, mtime, is_dir, False, 0)


def test_diff_result_defaults_are_independent() -> None:
    first = DiffResult()
    second = DiffResult()

    first.only_in_a.append("x")

    assert second.only_in_a == []


def test_quick_equal_same() -> None:
    a = meta("x", 100, 1000.0)
    b = meta("x", 100, 1001.0)

    assert Comparator.quick_equal(a, b)


def test_quick_equal_size_diff() -> None:
    a = meta("x", 100, 1000.0)
    b = meta("x", 200, 1000.0)

    assert not Comparator.quick_equal(a, b)


def test_quick_equal_mtime_exceed() -> None:
    a = meta("x", 100, 1000.0)
    b = meta("x", 100, 1005.0)

    assert not Comparator.quick_equal(a, b)


def test_quick_equal_exact_mtime() -> None:
    a = meta("x", 100, 1000.0)
    b = meta("x", 100, 1000.0)

    assert Comparator.quick_equal(a, b)


def test_hash_equal_same(tmp_path: Path) -> None:
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f1.write_text("hello world")
    f2.write_text("hello world")

    assert Comparator.hash_equal(f1, f2)


def test_hash_equal_diff(tmp_path: Path) -> None:
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f1.write_text("hello")
    f2.write_text("world")

    assert not Comparator.hash_equal(f1, f2)


def test_hash_equal_streams_reads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f1 = tmp_path / "a.bin"
    f2 = tmp_path / "b.bin"
    f1.write_bytes(b"a" * 9000)
    f2.write_bytes(b"a" * 9000)
    read_sizes: list[int] = []
    real_open = Path.open

    class TrackingFile:
        def __init__(self, file_obj: object) -> None:
            self.file_obj = file_obj

        def __enter__(self) -> "TrackingFile":
            self.file_obj.__enter__()
            return self

        def __exit__(self, *args: object) -> object:
            return self.file_obj.__exit__(*args)

        def read(self, size: int = -1) -> bytes:
            read_sizes.append(size)
            return self.file_obj.read(size)

    def tracking_open(path: Path, *args: object, **kwargs: object) -> TrackingFile:
        return TrackingFile(real_open(path, *args, **kwargs))

    monkeypatch.setattr(Path, "open", tracking_open)

    assert Comparator.hash_equal(f1, f2)
    assert read_sizes
    assert all(size == 8192 for size in read_sizes)


def test_hash_equal_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        Comparator.hash_equal(tmp_path / "missing-a", tmp_path / "missing-b")


def test_diff_full() -> None:
    same = meta("f2", 10, 1000.0)
    a_meta = {
        "f1": meta("f1", 10, 1000.0),
        "f2": same,
        "f3": meta("f3", 10, 1000.0),
    }
    b_meta = {
        "f2": same,
        "f3": meta("f3", 20, 2000.0),
        "f4": meta("f4", 10, 1000.0),
    }

    d = Comparator.diff(a_meta, b_meta)

    assert "f1" in d.only_in_a
    assert "f4" in d.only_in_b
    assert "f2" in d.both_same
    assert any(item[0] == "f3" for item in d.both_diff)


def test_diff_type_conflict() -> None:
    a_meta = {"x": meta("x", 10, 1000.0, False)}
    b_meta = {"x": meta("x", 0, 1000.0, True)}

    d = Comparator.diff(a_meta, b_meta)

    assert "x" in d.type_conflict
    assert d.both_diff == []


def test_diff_identical() -> None:
    metadata = {"a": meta("a", 10, 1000.0)}

    d = Comparator.diff(metadata, dict(metadata))

    assert d.only_in_a == []
    assert d.only_in_b == []
    assert d.both_diff == []
    assert d.type_conflict == []
    assert "a" in d.both_same

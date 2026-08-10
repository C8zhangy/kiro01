import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from core.filter import ExcludeFilter  # noqa: E402


def test_simple_glob() -> None:
    f = ExcludeFilter(["*.tmp"])

    assert f.is_excluded(Path("D:/x/foo.tmp"), Path("D:/x"))
    assert not f.is_excluded(Path("D:/x/foo.txt"), Path("D:/x"))
    assert not f.is_excluded(Path("D:/x/foo.tmpx"), Path("D:/x"))


def test_file_pattern_does_not_match_directory_name() -> None:
    f = ExcludeFilter(["*.tmp"])

    assert not f.is_excluded(Path("D:/x/tmp/file.txt"), Path("D:/x"))


def test_directory_pattern() -> None:
    f = ExcludeFilter(["node_modules/"])

    assert f.is_excluded(Path("D:/proj/node_modules/sub/a.js"), Path("D:/proj"))
    assert f.is_excluded(Path("D:/proj/src/node_modules/pkg/x.js"), Path("D:/proj"))
    assert not f.is_excluded(Path("D:/proj/src/a.js"), Path("D:/proj"))


def test_case_insensitive() -> None:
    f = ExcludeFilter(["Thumbs.db"])

    assert f.is_excluded(Path("D:/x/THUMBS.DB"), Path("D:/x"))
    assert f.is_excluded(Path("D:/x/thumbs.db"), Path("D:/x"))


def test_office_temp() -> None:
    f = ExcludeFilter(["~$*"])

    assert f.is_excluded(Path("D:/x/~$report.docx"), Path("D:/x"))
    assert not f.is_excluded(Path("D:/x/report.docx"), Path("D:/x"))


def test_empty_patterns() -> None:
    f = ExcludeFilter([])

    assert not f.is_excluded(Path("D:/x/any.file"), Path("D:/x"))


def test_path_outside_root() -> None:
    f = ExcludeFilter(["*.tmp"])

    assert not f.is_excluded(Path("E:/other/foo.tmp"), Path("D:/x"))


def test_update_patterns() -> None:
    f = ExcludeFilter(["*.tmp"])

    assert f.is_excluded(Path("D:/x/foo.tmp"), Path("D:/x"))
    f.update_patterns(["*.log"])
    assert not f.is_excluded(Path("D:/x/foo.tmp"), Path("D:/x"))
    assert f.is_excluded(Path("D:/x/foo.log"), Path("D:/x"))


def test_pycache_pattern() -> None:
    f = ExcludeFilter(["__pycache__/"])

    assert f.is_excluded(
        Path("D:/proj/src/__pycache__/module.cpython-311.pyc"),
        Path("D:/proj"),
    )

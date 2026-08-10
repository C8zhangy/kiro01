from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest
from openpyxl.utils.exceptions import InvalidFileException


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from bootstrap import file_lock_probe, sqlite_schema
from bootstrap.file_lock_probe import InsufficientDiskSpaceError, check_disk_space
from bootstrap.logging_center import LOG_DATE_FORMAT
from bootstrap.sqlite_schema import DatabaseCorruptionError, init_database
from dedup import dedup_engine
from decision import _task_history_helpers
from io_layer import excel_reader
from io_layer.excel_reader import ExcelFormatError, read_excel
from persistence import repo_task_history
from ui import sample_intake_mapper


def test_excel_invalid_file_exception_has_chinese_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """openpyxl InvalidFileException 会被转为中文 ExcelFormatError。"""
    file_path = tmp_path / "broken.xlsx"
    file_path.write_bytes(b"broken")
    monkeypatch.setattr(
        excel_reader,
        "load_workbook",
        lambda *args, **kwargs: (_ for _ in ()).throw(InvalidFileException("bad")),
    )

    with pytest.raises(ExcelFormatError, match="无法读取 .xlsx 文件"):
        read_excel(file_path)


def test_sqlite_integrity_failure_raises_and_logs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """integrity_check 非 ok 时抛 DatabaseCorruptionError 并记录错误日志。"""
    fake_connection = _FakeConnection()
    monkeypatch.setattr(sqlite_schema.sqlite3, "connect", lambda _: fake_connection)
    caplog.set_level(logging.ERROR, logger="bootstrap.sqlite_schema")

    with pytest.raises(DatabaseCorruptionError, match="integrity_check"):
        init_database(tmp_path / "broken.db")

    assert fake_connection.closed is True
    assert "SQLite integrity_check 失败" in caplog.text


def test_disk_space_low_raises_insufficient_space(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """磁盘剩余空间低于阈值时提前抛 InsufficientDiskSpaceError。"""
    usage = _DiskUsage(total=100, used=95, free=5)
    monkeypatch.setattr(file_lock_probe.shutil, "disk_usage", lambda _: usage)

    with pytest.raises(InsufficientDiskSpaceError, match="磁盘空间不足"):
        check_disk_space(tmp_path, 6)


def test_file_occupied_error_code_has_chinese_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """文件占用错误码会返回 True 并输出明确中文提示。"""
    caplog.set_level(logging.WARNING, logger="bootstrap.file_lock_probe")
    locked_file = tmp_path / "locked.xlsx"

    result = file_lock_probe._handle_open_failure(
        locked_file, file_lock_probe.ERROR_SHARING_VIOLATION
    )

    assert result is True
    assert "文件被占用" in caplog.text


def test_income_and_expense_coexist_uses_net_amount() -> None:
    """同一交易同时存在收入和支出时按收入减支出计算净额。"""
    assert sample_intake_mapper._net_amount("100.50", "40.25") == 60.25
    assert sample_intake_mapper._amount_for_key("100", "40") == "60.0"


def test_timestamp_formats_include_seconds() -> None:
    """运行日志和任务记录时间戳格式统一精确到秒。"""
    assert LOG_DATE_FORMAT == "%Y-%m-%d %H:%M:%S"
    assert dedup_engine._TS_FMT == "%Y-%m-%d %H:%M:%S"
    assert repo_task_history._TS_FMT == "%Y-%m-%d %H:%M:%S"
    assert _task_history_helpers._TS_FMT == "%Y-%m-%d %H:%M:%S"


class _FakeCursor:
    def __init__(self, one: tuple[str] | None = None, rows: list[tuple[str]] | None = None) -> None:
        self._one = one
        self._rows = rows or []

    def fetchone(self) -> tuple[str] | None:
        return self._one

    def fetchall(self) -> list[tuple[str]]:
        return self._rows


class _FakeConnection:
    def __init__(self) -> None:
        self.closed = False

    def execute(self, statement: str) -> _FakeCursor:
        if statement == "PRAGMA journal_mode = WAL":
            return _FakeCursor(one=("wal",))
        if statement == "PRAGMA integrity_check":
            return _FakeCursor(rows=[("database disk image is malformed",)])
        return _FakeCursor()

    def close(self) -> None:
        self.closed = True

    def __enter__(self) -> "_FakeConnection":
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _DiskUsage:
    def __init__(self, total: int, used: int, free: int) -> None:
        self.total = total
        self.used = used
        self.free = free

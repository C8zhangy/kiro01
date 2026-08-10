import logging
import re
from logging.handlers import RotatingFileHandler

import pytest

from src.logger import (
    BACKUP_COUNT,
    LOG_DATEFMT,
    LOG_FORMAT,
    MAX_BYTES,
    get_app_logger,
    get_sync_logger,
    setup_logging,
)


@pytest.fixture(autouse=True)
def clean_logging():
    yield
    logging.root.handlers.clear()
    sync_logger = logging.getLogger("sync")
    sync_logger.handlers.clear()
    sync_logger.propagate = True


def test_constants() -> None:
    assert LOG_FORMAT == "%(asctime)s | %(name)s | %(levelname)s | %(message)s"
    assert LOG_DATEFMT == "%Y-%m-%d %H:%M:%S"
    assert MAX_BYTES == 10 * 1024 * 1024
    assert BACKUP_COUNT == 5


def test_setup_creates_log_files(tmp_path) -> None:
    setup_logging("INFO", tmp_path)

    assert (tmp_path / "app.log").exists()
    assert (tmp_path / "sync.log").exists()


def test_app_log_written(tmp_path) -> None:
    setup_logging("INFO", tmp_path)
    get_app_logger("test").info("hello")

    content = (tmp_path / "app.log").read_text(encoding="utf-8")

    assert "hello" in content
    assert "test" in content
    assert "INFO" in content


def test_sync_log_isolation(tmp_path) -> None:
    setup_logging("INFO", tmp_path)
    get_sync_logger().info("synced")

    sync_content = (tmp_path / "sync.log").read_text(encoding="utf-8")
    app_content = (tmp_path / "app.log").read_text(encoding="utf-8")

    assert "synced" in sync_content
    assert "synced" not in app_content


def test_chinese_support(tmp_path) -> None:
    setup_logging("INFO", tmp_path)
    get_app_logger("test").info("复制完成：D:\\工作")

    content = (tmp_path / "app.log").read_text(encoding="utf-8")

    assert "工作" in content


def test_setup_idempotent(tmp_path) -> None:
    setup_logging("INFO", tmp_path)
    setup_logging("INFO", tmp_path)
    get_app_logger("test").info("once")

    content = (tmp_path / "app.log").read_text(encoding="utf-8")

    assert content.count("once") == 1


def test_log_format(tmp_path) -> None:
    setup_logging("INFO", tmp_path)
    get_app_logger("mymodule").warning("something")

    content = (tmp_path / "app.log").read_text(encoding="utf-8")

    assert re.search(
        r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \\| mymodule \\| WARNING \\| something",
        content,
    )


def test_debug_console(tmp_path, capsys) -> None:
    setup_logging("DEBUG", tmp_path)
    get_app_logger("test").debug("debug msg")

    captured = capsys.readouterr()

    assert "debug msg" in captured.err or "debug msg" in captured.out


def test_file_handlers_use_utf8_and_delay(tmp_path) -> None:
    setup_logging("INFO", tmp_path)
    handlers = logging.root.handlers + logging.getLogger("sync").handlers
    file_handlers = [h for h in handlers if isinstance(h, RotatingFileHandler)]

    assert file_handlers
    assert all(h.encoding == "utf-8" for h in file_handlers)
    assert all(h.delay is True for h in file_handlers)


def test_sync_logger_does_not_propagate(tmp_path) -> None:
    setup_logging("INFO", tmp_path)

    assert get_sync_logger().propagate is False

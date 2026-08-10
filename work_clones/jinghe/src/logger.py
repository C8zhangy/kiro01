"""Application and sync logging setup."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from src.utils.paths import get_log_dir

LOG_FORMAT: str = "%(asctime)s | %(name)s | %(levelname)s | %(message)s"
LOG_DATEFMT: str = "%Y-%m-%d %H:%M:%S"
MAX_BYTES: int = 10 * 1024 * 1024
BACKUP_COUNT: int = 5

_APP_HANDLER_MARKER = "_jinghe_app_handler"
_SYNC_HANDLER_MARKER = "_jinghe_sync_handler"
_CONSOLE_HANDLER_MARKER = "_jinghe_console_handler"


def setup_logging(level: str = "INFO", log_dir: Path | None = None) -> None:
    """初始化全局日志配置。

    Args:
        level: 日志级别字符串（"DEBUG"/"INFO"/"WARNING"/"ERROR"）。
        log_dir: 日志目录路径。None 时使用 get_log_dir() 默认路径。
    """
    target_dir = log_dir if log_dir is not None else get_log_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    app_log_path = target_dir / "app.log"
    sync_log_path = target_dir / "sync.log"
    app_log_path.touch(exist_ok=True)
    sync_log_path.touch(exist_ok=True)

    log_level = getattr(logging, level.upper(), logging.INFO)
    formatter = logging.Formatter(LOG_FORMAT, LOG_DATEFMT)
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    if not _has_marked_handler(root_logger, _APP_HANDLER_MARKER):
        app_handler = _make_file_handler(app_log_path, formatter, _APP_HANDLER_MARKER)
        root_logger.addHandler(app_handler)

    if log_level <= logging.DEBUG and not _has_marked_handler(root_logger, _CONSOLE_HANDLER_MARKER):
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setFormatter(formatter)
        console_handler.setLevel(log_level)
        setattr(console_handler, _CONSOLE_HANDLER_MARKER, True)
        root_logger.addHandler(console_handler)

    sync_logger = logging.getLogger("sync")
    sync_logger.setLevel(log_level)
    sync_logger.propagate = False
    if not _has_marked_handler(sync_logger, _SYNC_HANDLER_MARKER):
        sync_handler = _make_file_handler(sync_log_path, formatter, _SYNC_HANDLER_MARKER)
        sync_logger.addHandler(sync_handler)


def get_app_logger(module_name: str) -> logging.Logger:
    """获取运行日志的 logger。

    Args:
        module_name: 模块名，通常传 __name__。

    Returns:
        配置好的 Logger 实例。
    """
    return logging.getLogger(module_name)


def get_sync_logger() -> logging.Logger:
    """获取业务日志的 logger。

    Returns:
        业务日志 Logger 实例。
    """
    logger = logging.getLogger("sync")
    logger.propagate = False
    return logger


def _make_file_handler(
    path: Path,
    formatter: logging.Formatter,
    marker: str,
) -> RotatingFileHandler:
    handler = RotatingFileHandler(
        path,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
        delay=True,
    )
    handler.setFormatter(formatter)
    setattr(handler, marker, True)
    return handler


def _has_marked_handler(logger: logging.Logger, marker: str) -> bool:
    return any(getattr(handler, marker, False) for handler in logger.handlers)

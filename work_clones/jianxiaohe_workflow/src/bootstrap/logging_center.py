from __future__ import annotations

import logging
import logging.handlers
import os
import queue
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any


LOG_FORMAT: str = "%(asctime)s | %(module_name)s | %(levelname)s | %(message)s"
LOG_DATE_FORMAT: str = "%Y-%m-%d %H:%M:%S"
LOG_SUBDIR: str = "00 运行日志"
LOG_FILENAME_PATTERN: str = "Log_%Y%m%d_%H%M%S.txt"
QUEUE_MAX_SIZE: int = 10000

_SENTINEL = object()
_STATE_LOCK = threading.RLock()
_LOG_QUEUE: queue.Queue[Any] | None = None
_QUEUE_HANDLER: _DropOldestQueueHandler | None = None
_FILE_HANDLER: _SessionFileHandler | None = None
_CONSUMER_THREAD: threading.Thread | None = None


class _DropOldestQueueHandler(logging.handlers.QueueHandler):
    """队列满时丢弃最旧消息并计数。"""

    dropped_count: int

    def __init__(self, log_queue: queue.Queue[Any]) -> None:
        super().__init__(log_queue)
        self.dropped_count = 0
        self._drop_lock = threading.Lock()

    def enqueue(self, record: logging.LogRecord) -> None:
        """非阻塞入队；队列满则移除队首并计数。"""
        while True:
            try:
                self.queue.put_nowait(record)
                return
            except queue.Full:
                self._drop_oldest()

    def _drop_oldest(self) -> None:
        try:
            self.queue.get_nowait()
        except queue.Empty:
            return
        self.queue.task_done()
        with self._drop_lock:
            self.dropped_count += 1


class _ErrorContextFilter(logging.Filter):
    """为 ERROR+ 级别记录注入 task_id / file / row_index / func_name / traceback。"""

    def filter(self, record: logging.LogRecord) -> bool:
        """注入模块名和 ERROR+ 上下文字段。"""
        if not hasattr(record, "module_name"):
            record.module_name = record.name
        if record.levelno >= logging.ERROR:
            self._inject_error_context(record)
        return True

    def _inject_error_context(self, record: logging.LogRecord) -> None:
        if getattr(record, "_error_context_injected", False):
            return
        record.task_id = getattr(record, "task_id", "-")
        record.file = getattr(record, "file", record.pathname)
        record.row_index = getattr(record, "row_index", "-")
        record.func_name = getattr(record, "func_name", record.funcName)
        record.traceback = _format_stack()
        record.msg = (
            f"{record.getMessage()} | task_id={record.task_id} | file={record.file} "
            f"| row_index={record.row_index} | func_name={record.func_name} "
            f"| traceback={record.traceback}"
        )
        record.args = ()
        record._error_context_injected = True


class _SessionFileHandler(logging.FileHandler):
    """每次程序运行创建独立日志文件，文件名含精确到秒的时间戳。"""

    def __init__(self, log_dir: Path) -> None:
        filepath = log_dir / _current_datetime().strftime(LOG_FILENAME_PATTERN)
        super().__init__(filename=os.fspath(filepath), encoding="utf-8", delay=True)


def init_logging(data_dir: Path, log_level: str = "INFO") -> None:
    """初始化日志系统：创建队列、启动消费线程、配置 root logger。"""
    log_dir = Path(data_dir) / LOG_SUBDIR
    log_dir.mkdir(parents=True, exist_ok=True)
    level = _resolve_log_level(log_level)

    with _STATE_LOCK:
        _stop_logging_locked()
        log_queue: queue.Queue[Any] = queue.Queue(maxsize=QUEUE_MAX_SIZE)
        file_handler = _build_file_handler(log_dir, level)
        queue_handler = _DropOldestQueueHandler(log_queue)
        queue_handler.setLevel(level)
        queue_handler.addFilter(_ErrorContextFilter())

        root_logger = logging.getLogger()
        root_logger.setLevel(level)
        root_logger.addHandler(queue_handler)

        consumer = threading.Thread(
            target=_consume_log_queue,
            args=(log_queue, file_handler),
            name="logging-center-consumer",
            daemon=True,
        )
        consumer.start()
        _set_state(log_queue, queue_handler, file_handler, consumer)


def shutdown_logging() -> None:
    """停止日志消费线程，刷新并关闭所有 handler。"""
    with _STATE_LOCK:
        _stop_logging_locked()


def get_logger(module_name: str) -> logging.Logger:
    """返回带模块名的 Logger 实例。"""
    logger = logging.getLogger(module_name)
    logger.setLevel(logging.NOTSET)
    logger.propagate = True
    return logger


def _build_file_handler(log_dir: Path, level: int) -> _SessionFileHandler:
    handler = _SessionFileHandler(log_dir)
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT))
    return handler


def _consume_log_queue(
    log_queue: queue.Queue[Any], file_handler: logging.Handler
) -> None:
    try:
        while True:
            item = log_queue.get()
            try:
                if item is _SENTINEL:
                    return
                file_handler.handle(item)
            finally:
                log_queue.task_done()
    finally:
        file_handler.flush()
        file_handler.close()


def _set_state(
    log_queue: queue.Queue[Any],
    queue_handler: _DropOldestQueueHandler,
    file_handler: _SessionFileHandler,
    consumer: threading.Thread,
) -> None:
    global _CONSUMER_THREAD, _FILE_HANDLER, _LOG_QUEUE, _QUEUE_HANDLER
    _LOG_QUEUE = log_queue
    _QUEUE_HANDLER = queue_handler
    _FILE_HANDLER = file_handler
    _CONSUMER_THREAD = consumer


def _stop_logging_locked() -> None:
    global _CONSUMER_THREAD, _FILE_HANDLER, _LOG_QUEUE, _QUEUE_HANDLER
    root_logger = logging.getLogger()
    if _QUEUE_HANDLER is not None:
        root_logger.removeHandler(_QUEUE_HANDLER)
        _QUEUE_HANDLER.close()
    if _LOG_QUEUE is not None and _CONSUMER_THREAD is not None:
        _LOG_QUEUE.put(_SENTINEL)
        _CONSUMER_THREAD.join(timeout=5)
        if _CONSUMER_THREAD.is_alive():
            raise RuntimeError("日志消费线程停止超时")
    elif _FILE_HANDLER is not None:
        _FILE_HANDLER.flush()
        _FILE_HANDLER.close()
    _LOG_QUEUE = None
    _QUEUE_HANDLER = None
    _FILE_HANDLER = None
    _CONSUMER_THREAD = None


def _resolve_log_level(log_level: str) -> int:
    level = getattr(logging, log_level.upper(), None)
    if not isinstance(level, int):
        raise ValueError(f"未知日志级别：{log_level}")
    return level


def _current_datetime() -> datetime:
    return datetime.now()


def _format_stack() -> str:
    frames = traceback.format_stack(limit=12)
    return " ".join(frame.strip().replace("\n", "\\n") for frame in frames)

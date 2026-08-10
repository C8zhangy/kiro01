from __future__ import annotations

import logging
import queue
import re
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from bootstrap import logging_center
from bootstrap.logging_center import (
    LOG_FILENAME_PATTERN,
    LOG_SUBDIR,
    _DropOldestQueueHandler,
    get_logger,
    init_logging,
    shutdown_logging,
)


LINE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| [\w.]+ \| "
    r"(INFO|WARNING|ERROR) \| .+$"
)


class LoggingCenterTests(unittest.TestCase):
    """日志中心验收测试。"""

    def tearDown(self) -> None:
        """确保每个测试结束后日志线程关闭。"""
        shutdown_logging()

    def test_single_thread_format_and_shared_file(self) -> None:
        """单线程日志逐行符合格式，多个 logger 写入同一文件。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir)
            init_logging(data_dir, "INFO")
            alpha = get_logger("alpha")
            beta = get_logger("beta")

            for index in range(100):
                alpha.info("message %s", index)
            beta.warning("shared file")
            shutdown_logging()

            log_path = _today_log_path(data_dir)
            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertTrue((data_dir / LOG_SUBDIR).is_dir())
            self.assertEqual(101, len(lines))
            self.assertTrue(all(LINE_RE.match(line) for line in lines))
            self.assertIn(" | alpha | INFO | message 0", lines[0])
            self.assertIn(" | beta | WARNING | shared file", lines[-1])
            self.assertNotRegex(lines[0], r"\d{2}:\d{2}:\d{2},\d{3}")

    def test_concurrent_logging_has_no_loss(self) -> None:
        """4 个线程并发写入不会丢失或产生交错乱行。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir)
            init_logging(data_dir, "INFO")
            logger = get_logger("worker")

            def write_batch(worker_id: int) -> None:
                for index in range(500):
                    logger.info("worker=%s index=%s", worker_id, index)

            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(write_batch, range(4)))
            shutdown_logging()

            lines = _today_log_path(data_dir).read_text(encoding="utf-8").splitlines()
            self.assertEqual(2000, len(lines))
            self.assertTrue(all(LINE_RE.match(line) for line in lines))
            self.assertEqual(2000, len(set(lines)))

    def test_queue_full_drops_oldest_and_counts(self) -> None:
        """队列满时丢弃最旧记录并累计 dropped_count。"""
        log_queue: queue.Queue[logging.LogRecord] = queue.Queue(maxsize=10)
        handler = _DropOldestQueueHandler(log_queue)

        for index in range(50):
            record = logging.LogRecord(
                "drop", logging.INFO, __file__, 1, "message %s", (index,), None
            )
            handler.enqueue(record)

        self.assertEqual(10, log_queue.qsize())
        self.assertEqual(40, handler.dropped_count)
        first_kept = log_queue.get_nowait()
        self.assertEqual("message 40", first_kept.getMessage())

    def test_error_context_is_appended(self) -> None:
        """ERROR 日志包含任务、文件、行号、函数名和堆栈。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir)
            init_logging(data_dir, "INFO")
            logger = get_logger("error.module")

            logger.error(
                "failed",
                extra={"task_id": "T-1", "file": "input.xlsx", "row_index": 7},
            )
            shutdown_logging()

            line = _today_log_path(data_dir).read_text(encoding="utf-8")
            self.assertIn("task_id=T-1", line)
            self.assertIn("file=input.xlsx", line)
            self.assertIn("row_index=7", line)
            self.assertIn("func_name=test_error_context_is_appended", line)
            self.assertIn("traceback=", line)

    def test_shutdown_then_write_does_not_raise(self) -> None:
        """shutdown 后再次写日志优雅降级，不抛异常。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir)
            init_logging(data_dir, "INFO")
            logger = get_logger("after.shutdown")
            logger.info("before shutdown")
            shutdown_logging()

            logger.info("after shutdown")

            lines = _today_log_path(data_dir).read_text(encoding="utf-8").splitlines()
            self.assertEqual(1, len(lines))
            self.assertIn("before shutdown", lines[0])

    def test_repeated_init_does_not_duplicate_handlers(self) -> None:
        """重复 init 不产生重复写入。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir)
            init_logging(data_dir, "INFO")
            init_logging(data_dir, "INFO")
            get_logger("repeat").info("once")
            shutdown_logging()

            lines = _today_log_path(data_dir).read_text(encoding="utf-8").splitlines()
            self.assertEqual(1, len(lines))

    def test_rollover_uses_new_date_filename(self) -> None:
        """模拟跨午夜时轮转到新日期文件名。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir)
            first_dt = datetime(2026, 5, 23, 23, 59, 59)
            second_dt = datetime(2026, 5, 24, 0, 0, 1)

            with patch.object(logging_center, "_current_datetime", return_value=first_dt):
                init_logging(data_dir, "INFO")
                logger = get_logger("rollover")
                logger.info("before midnight")
                first_path = _dated_log_path(data_dir, first_dt)
                self.assertTrue(_wait_for_line_count(first_path, 1))

            handler = logging_center._FILE_HANDLER
            self.assertIsNotNone(handler)
            handler.rolloverAt = 0

            with patch.object(logging_center, "_current_datetime", return_value=second_dt):
                logger.info("after midnight")
                shutdown_logging()

            second_path = _dated_log_path(data_dir, second_dt)
            self.assertIn("before midnight", first_path.read_text(encoding="utf-8"))
            self.assertIn("after midnight", second_path.read_text(encoding="utf-8"))


def _today_log_path(data_dir: Path) -> Path:
    return _dated_log_path(data_dir, logging_center._current_datetime())


def _dated_log_path(data_dir: Path, when: datetime) -> Path:
    return data_dir / LOG_SUBDIR / when.strftime(LOG_FILENAME_PATTERN)


def _wait_for_line_count(path: Path, expected: int) -> bool:
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if path.exists():
            lines = path.read_text(encoding="utf-8").splitlines()
            if len(lines) >= expected:
                return True
        time.sleep(0.01)
    return False


if __name__ == "__main__":
    unittest.main()

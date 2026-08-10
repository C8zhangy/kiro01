"""tests/unit/test_retry_queue.py — RetryQueue 单元测试。"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.retry_queue import RetryItem, RetryQueue


# ---------------------------------------------------------------------------
# 辅助工具
# ---------------------------------------------------------------------------

def wait_until(predicate, timeout: float = 5.0, interval: float = 0.05) -> bool:
    """轮询等待 predicate 为 True，超时返回 False。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def make_queue(**kwargs) -> RetryQueue:
    return RetryQueue(interval_seconds=1, max_retries=3, **kwargs)


# ---------------------------------------------------------------------------
# add / remove / get_pending / __len__
# ---------------------------------------------------------------------------

class TestQueueOperations:
    def test_add_new_item(self, tmp_path):
        q = make_queue()
        src = tmp_path / "a.txt"
        src.write_bytes(b"x")
        q.add("p1", src, tmp_path / "dst" / "a.txt", "copy", PermissionError("locked"))
        assert len(q) == 1

    def test_add_duplicate_merges(self, tmp_path):
        q = make_queue()
        src = tmp_path / "a.txt"
        src.write_bytes(b"x")
        dst1 = tmp_path / "dst1" / "a.txt"
        dst2 = tmp_path / "dst2" / "a.txt"
        q.add("p1", src, dst1, "copy", PermissionError("first"))
        q.add("p1", src, dst2, "rename", PermissionError("second"))
        assert len(q) == 1
        items = q.get_pending()
        assert items[0].operation == "rename"
        assert items[0].dst == dst2

    def test_remove_existing(self, tmp_path):
        q = make_queue()
        src = tmp_path / "a.txt"
        src.write_bytes(b"x")
        q.add("p1", src, tmp_path / "dst" / "a.txt", "copy", PermissionError())
        q.remove(src)
        assert len(q) == 0

    def test_remove_nonexistent_no_error(self, tmp_path):
        q = make_queue()
        q.remove(tmp_path / "ghost.txt")  # 不应抛异常

    def test_get_pending_returns_snapshot(self, tmp_path):
        q = make_queue()
        src = tmp_path / "a.txt"
        src.write_bytes(b"x")
        q.add("p1", src, tmp_path / "dst" / "a.txt", "copy", PermissionError())
        items = q.get_pending()
        assert len(items) == 1
        assert isinstance(items[0], RetryItem)

    def test_len_empty(self):
        q = make_queue()
        assert len(q) == 0

    def test_add_sets_next_retry_in_future(self, tmp_path):
        q = make_queue()
        src = tmp_path / "a.txt"
        src.write_bytes(b"x")
        before = time.time()
        q.add("p1", src, tmp_path / "dst" / "a.txt", "copy", PermissionError())
        items = q.get_pending()
        assert items[0].next_retry >= before + 0.9  # interval=1


# ---------------------------------------------------------------------------
# start / stop 幂等
# ---------------------------------------------------------------------------

class TestLifecycle:
    def test_start_stop(self):
        q = make_queue()
        q.start()
        assert q._thread is not None and q._thread.is_alive()
        q.stop()
        assert q._thread is None

    def test_start_idempotent(self):
        q = make_queue()
        q.start()
        t1 = q._thread
        q.start()
        assert q._thread is t1  # 同一线程
        q.stop()

    def test_stop_idempotent(self):
        q = make_queue()
        q.start()
        q.stop()
        q.stop()  # 不应报错


# ---------------------------------------------------------------------------
# 重试成功
# ---------------------------------------------------------------------------

class TestRetrySuccess:
    def test_retry_success_calls_callback(self, tmp_path):
        callback = MagicMock()
        q = RetryQueue(on_retry_success=callback, interval_seconds=1, max_retries=3)

        src = tmp_path / "a.txt"
        src.write_bytes(b"hello")
        dst = tmp_path / "dst" / "a.txt"

        # 先让 next_retry 立即到期
        q.add("p1", src, dst, "copy", PermissionError())
        with q._lock:
            q._items[src.as_posix()].next_retry = 0.0

        q.start()
        assert wait_until(lambda: callback.called, timeout=5)
        q.stop()

        callback.assert_called_once_with("p1", src, dst, "copy")
        assert len(q) == 0

    def test_retry_success_removes_item(self, tmp_path):
        q = RetryQueue(interval_seconds=1, max_retries=3)
        src = tmp_path / "b.txt"
        src.write_bytes(b"data")
        q.add("p1", src, tmp_path / "dst" / "b.txt", "copy", PermissionError())
        with q._lock:
            q._items[src.as_posix()].next_retry = 0.0

        q.start()
        assert wait_until(lambda: len(q) == 0, timeout=5)
        q.stop()


# ---------------------------------------------------------------------------
# 重试失败（文件仍被占用）
# ---------------------------------------------------------------------------

class TestRetryFailure:
    def test_retry_count_increments(self, tmp_path):
        q = RetryQueue(interval_seconds=1, max_retries=5)
        src = tmp_path / "locked.txt"
        src.write_bytes(b"x")
        dst = tmp_path / "dst" / "locked.txt"
        q.add("p1", src, dst, "copy", PermissionError())
        with q._lock:
            q._items[src.as_posix()].next_retry = 0.0

        # mock open 抛 PermissionError
        with patch("builtins.open", side_effect=PermissionError("still locked")):
            q._process_ready()

        items = q.get_pending()
        assert items[0].retry_count == 1

    def test_max_retries_removes_item(self, tmp_path):
        q = RetryQueue(interval_seconds=1, max_retries=2)
        src = tmp_path / "locked.txt"
        src.write_bytes(b"x")
        q.add("p1", src, tmp_path / "dst" / "locked.txt", "copy", PermissionError())

        with patch("builtins.open", side_effect=PermissionError("locked")):
            for _ in range(3):
                with q._lock:
                    item = q._items.get(src.as_posix())
                    if item:
                        item.next_retry = 0.0
                q._process_ready()

        assert len(q) == 0  # 超过 max_retries，已移除


# ---------------------------------------------------------------------------
# 并发安全
# ---------------------------------------------------------------------------

class TestConcurrency:
    def test_concurrent_add_remove(self, tmp_path):
        q = make_queue()
        errors = []

        def adder():
            for i in range(50):
                src = tmp_path / f"file_{i}.txt"
                src.write_bytes(b"x")
                try:
                    q.add("p1", src, tmp_path / "dst" / f"file_{i}.txt",
                          "copy", PermissionError())
                except Exception as e:
                    errors.append(e)

        def remover():
            for i in range(50):
                try:
                    q.remove(tmp_path / f"file_{i}.txt")
                except Exception as e:
                    errors.append(e)

        t1 = threading.Thread(target=adder)
        t2 = threading.Thread(target=remover)
        t1.start(); t2.start()
        t1.join(); t2.join()

        assert errors == []

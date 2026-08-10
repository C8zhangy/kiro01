"""DebounceFilter 和 EventBurstDetector 单元测试。"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.watcher import DebounceFilter, EventBurstDetector, FileEvent  # noqa: E402


# ---------------------------------------------------------------------------
# 辅助工厂
# ---------------------------------------------------------------------------

def make_event(
    path: str = "/tmp/a.txt",
    event_type: str = "modified",
    source_id: str = "A",
) -> FileEvent:
    return FileEvent(
        type=event_type,
        src_path=Path(path),
        dest_path=None,
        is_directory=False,
        timestamp=time.time(),
        source_id=source_id,
    )


# ---------------------------------------------------------------------------
# DebounceFilter 测试
# ---------------------------------------------------------------------------

class TestDebounceFilter:
    def test_same_path_multiple_modified_flush_once(self) -> None:
        """同路径 10 次 modified → flush_callback 收到 1 个事件。"""
        received: list[list[FileEvent]] = []
        df = DebounceFilter(window_seconds=0.1, flush_callback=received.append)

        for _ in range(10):
            df.feed(make_event("/tmp/a.txt", "modified"))

        # 等待窗口结束
        time.sleep(0.3)
        assert len(received) == 1
        assert len(received[0]) == 1
        assert received[0][0].src_path == Path("/tmp/a.txt")

    def test_deleted_event_flushes_immediately(self) -> None:
        """删除事件不合并，立即 flush，不等窗口。"""
        received: list[list[FileEvent]] = []
        df = DebounceFilter(window_seconds=5.0, flush_callback=received.append)

        df.feed(make_event("/tmp/b.txt", "deleted"))

        # 不等窗口，立即检查
        assert len(received) == 1
        assert received[0][0].type == "deleted"

    def test_different_paths_independent_debounce(self) -> None:
        """不同路径各自独立去抖，flush 收到多个事件。"""
        received: list[list[FileEvent]] = []
        df = DebounceFilter(window_seconds=0.1, flush_callback=received.append)

        df.feed(make_event("/tmp/x.txt", "modified"))
        df.feed(make_event("/tmp/y.txt", "modified"))

        time.sleep(0.3)
        # 两个路径合并在同一批次 flush
        all_events = [e for batch in received for e in batch]
        paths = {e.src_path for e in all_events}
        assert Path("/tmp/x.txt") in paths
        assert Path("/tmp/y.txt") in paths

    def test_explicit_flush_triggers_callback_immediately(self) -> None:
        """显式调用 flush() → 立即触发 callback，清空 pending。"""
        received: list[list[FileEvent]] = []
        df = DebounceFilter(window_seconds=5.0, flush_callback=received.append)

        df.feed(make_event("/tmp/c.txt", "modified"))
        assert len(received) == 0  # 窗口未到，尚未 flush

        df.flush()
        assert len(received) == 1
        assert received[0][0].src_path == Path("/tmp/c.txt")

    def test_cancel_does_not_trigger_callback(self) -> None:
        """cancel() 后 timer 不触发 callback。"""
        received: list[list[FileEvent]] = []
        df = DebounceFilter(window_seconds=0.1, flush_callback=received.append)

        df.feed(make_event("/tmp/d.txt", "modified"))
        df.cancel()

        time.sleep(0.3)
        assert len(received) == 0

    def test_timer_reset_on_each_feed(self) -> None:
        """每次 feed 重置窗口，最后一次 feed 后才 flush。"""
        received: list[list[FileEvent]] = []
        df = DebounceFilter(window_seconds=0.15, flush_callback=received.append)

        # 连续 feed，每次间隔 0.05s（小于窗口），窗口应被持续重置
        for _ in range(5):
            df.feed(make_event("/tmp/e.txt", "modified"))
            time.sleep(0.05)

        # 此时窗口尚未结束
        assert len(received) == 0

        # 等待窗口结束
        time.sleep(0.3)
        assert len(received) == 1

    def test_no_callback_no_error(self) -> None:
        """flush_callback=None 时不报错。"""
        df = DebounceFilter(window_seconds=0.1, flush_callback=None)
        df.feed(make_event("/tmp/f.txt", "modified"))
        time.sleep(0.3)  # 不应抛异常

    def test_flush_after_cancel_is_empty(self) -> None:
        """cancel 后再 flush，pending 已清空，callback 不触发。"""
        received: list[list[FileEvent]] = []
        df = DebounceFilter(window_seconds=5.0, flush_callback=received.append)

        df.feed(make_event("/tmp/g.txt", "modified"))
        df.cancel()
        df.flush()

        assert len(received) == 0

    def test_thread_safety_concurrent_feeds(self) -> None:
        """多线程并发 feed 不崩溃，最终 flush 收到事件。"""
        received: list[list[FileEvent]] = []
        df = DebounceFilter(window_seconds=0.2, flush_callback=received.append)

        def worker(path: str) -> None:
            for _ in range(20):
                df.feed(make_event(path, "modified"))
                time.sleep(0.005)

        threads = [threading.Thread(target=worker, args=(f"/tmp/t{i}.txt",)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        time.sleep(0.5)
        all_events = [e for batch in received for e in batch]
        assert len(all_events) >= 1  # 至少有事件被 flush


# ---------------------------------------------------------------------------
# EventBurstDetector 测试
# ---------------------------------------------------------------------------

class TestEventBurstDetector:
    def test_below_threshold_returns_false(self) -> None:
        """窗口内事件数 < threshold → 返回 False。"""
        det = EventBurstDetector(threshold=10, window=1.0)
        for _ in range(9):
            result = det.feed(make_event("/tmp/dir/a.txt"))
        assert result is False

    def test_at_threshold_returns_true(self) -> None:
        """第 threshold 次事件 → 返回 True。"""
        det = EventBurstDetector(threshold=10, window=1.0)
        result = False
        for _ in range(10):
            result = det.feed(make_event("/tmp/dir/a.txt"))
        assert result is True

    def test_expired_events_not_counted(self) -> None:
        """窗口外旧事件自动过期，重新计数。"""
        det = EventBurstDetector(threshold=5, window=0.2)

        # 先触发 4 次（未爆发）
        for _ in range(4):
            det.feed(make_event("/tmp/dir/b.txt"))

        # 等待窗口过期
        time.sleep(0.3)

        # 重新计数，4 次仍不爆发
        result = False
        for _ in range(4):
            result = det.feed(make_event("/tmp/dir/b.txt"))
        assert result is False

    def test_reset_clears_counter(self) -> None:
        """reset 后重新计数，不再爆发。"""
        det = EventBurstDetector(threshold=5, window=1.0)
        dir_path = Path("/tmp/dir")

        for _ in range(4):
            det.feed(make_event("/tmp/dir/c.txt"))

        det.reset(dir_path)

        # 重置后再 feed 4 次，不应爆发
        result = False
        for _ in range(4):
            result = det.feed(make_event("/tmp/dir/c.txt"))
        assert result is False

    def test_different_dirs_independent(self) -> None:
        """不同目录独立计数，互不影响。"""
        det = EventBurstDetector(threshold=3, window=1.0)

        # dir1 触发 2 次
        for _ in range(2):
            det.feed(make_event("/tmp/dir1/a.txt"))

        # dir2 触发 2 次，不应因 dir1 而爆发
        result = False
        for _ in range(2):
            result = det.feed(make_event("/tmp/dir2/b.txt"))
        assert result is False

    def test_burst_continues_after_threshold(self) -> None:
        """超过 threshold 后继续 feed，持续返回 True。"""
        det = EventBurstDetector(threshold=3, window=1.0)
        for _ in range(3):
            det.feed(make_event("/tmp/dir/d.txt"))

        # 再 feed 一次，仍应返回 True
        result = det.feed(make_event("/tmp/dir/d.txt"))
        assert result is True

    def test_reset_nonexistent_dir_no_error(self) -> None:
        """reset 不存在的目录不报错。"""
        det = EventBurstDetector(threshold=10, window=1.0)
        det.reset(Path("/nonexistent/dir"))  # 不应抛异常

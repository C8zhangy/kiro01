"""LoopGuard 单元测试。"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.loop_guard import LoopGuard  # noqa: E402


# ---------------------------------------------------------------------------
# 基础行为
# ---------------------------------------------------------------------------

class TestLoopGuardBasic:
    def test_mark_then_is_loop_returns_true(self, tmp_path: Path) -> None:
        """mark 后立即 is_loop → True。"""
        guard = LoopGuard(ttl_seconds=5.0)
        target = tmp_path / "a.txt"
        target.write_text("x")

        guard.mark(target)
        assert guard.is_loop(target) is True

    def test_unmarked_path_returns_false(self, tmp_path: Path) -> None:
        """未 mark 的路径 → False。"""
        guard = LoopGuard(ttl_seconds=5.0)
        assert guard.is_loop(tmp_path / "ghost.txt") is False

    def test_is_loop_after_ttl_returns_false(self, tmp_path: Path) -> None:
        """TTL 过期后 is_loop → False。"""
        guard = LoopGuard(ttl_seconds=0.1)
        target = tmp_path / "b.txt"
        target.write_text("x")

        guard.mark(target)
        time.sleep(0.3)
        assert guard.is_loop(target) is False

    def test_case_insensitive_on_windows(self, tmp_path: Path) -> None:
        """大小写无关：mark("A.txt") → is_loop("a.txt") == True（Windows normcase）。"""
        guard = LoopGuard(ttl_seconds=5.0)
        upper = tmp_path / "File.TXT"
        lower = tmp_path / "file.txt"
        upper.write_text("x")

        guard.mark(upper)
        # normcase 在 Windows 上统一小写，在 Linux 上不变
        # 测试 normcase 一致性：同一 resolve 结果
        import os
        expected = os.path.normcase(str(upper.resolve())) == os.path.normcase(str(lower.resolve()))
        if expected:
            assert guard.is_loop(lower) is True
        else:
            # Linux 区分大小写，跳过此断言
            pass


# ---------------------------------------------------------------------------
# clear_expired
# ---------------------------------------------------------------------------

class TestClearExpired:
    def test_clear_expired_removes_stale_marks(self, tmp_path: Path) -> None:
        """mark 后等 TTL → clear_expired → len == 0。"""
        guard = LoopGuard(ttl_seconds=0.1)
        for i in range(3):
            f = tmp_path / f"f{i}.txt"
            f.write_text("x")
            guard.mark(f)

        time.sleep(0.3)
        guard.clear_expired()
        assert len(guard) == 0

    def test_clear_expired_keeps_fresh_marks(self, tmp_path: Path) -> None:
        """mark 后立即 clear_expired → 未过期条目保留。"""
        guard = LoopGuard(ttl_seconds=5.0)
        target = tmp_path / "c.txt"
        target.write_text("x")

        guard.mark(target)
        guard.clear_expired()
        assert len(guard) == 1

    def test_clear_expired_mixed(self, tmp_path: Path) -> None:
        """部分过期、部分未过期 → 只删过期的。"""
        guard = LoopGuard(ttl_seconds=0.2)

        stale = tmp_path / "stale.txt"
        stale.write_text("x")
        guard.mark(stale)

        time.sleep(0.3)

        fresh = tmp_path / "fresh.txt"
        fresh.write_text("x")
        guard.mark(fresh)

        guard.clear_expired()
        assert len(guard) == 1
        assert guard.is_loop(fresh) is True
        assert guard.is_loop(stale) is False


# ---------------------------------------------------------------------------
# __len__
# ---------------------------------------------------------------------------

class TestLen:
    def test_len_counts_marks(self, tmp_path: Path) -> None:
        """多次 mark 不同路径 → 正确计数。"""
        guard = LoopGuard(ttl_seconds=5.0)
        for i in range(5):
            f = tmp_path / f"g{i}.txt"
            f.write_text("x")
            guard.mark(f)
        assert len(guard) == 5

    def test_len_same_path_mark_twice(self, tmp_path: Path) -> None:
        """同路径 mark 两次 → 计数仍为 1。"""
        guard = LoopGuard(ttl_seconds=5.0)
        target = tmp_path / "dup.txt"
        target.write_text("x")
        guard.mark(target)
        guard.mark(target)
        assert len(guard) == 1


# ---------------------------------------------------------------------------
# resolve 失败降级
# ---------------------------------------------------------------------------

class TestResolveFallback:
    def test_resolve_oserror_does_not_crash(self) -> None:
        """mock resolve 抛 OSError → 不崩溃，降级处理。"""
        guard = LoopGuard(ttl_seconds=5.0)
        fake_path = Path("/nonexistent/device/file.txt")

        with patch.object(Path, "resolve", side_effect=OSError("device gone")):
            guard.mark(fake_path)   # 不应抛异常
            result = guard.is_loop(fake_path)
            # 降级后用原始路径，mark 和 is_loop 应一致
            assert isinstance(result, bool)

    def test_resolve_oserror_is_loop_consistent(self) -> None:
        """resolve 失败时，mark 和 is_loop 使用相同降级路径，结果一致。"""
        guard = LoopGuard(ttl_seconds=5.0)
        fake_path = Path("/nonexistent/device/file.txt")

        with patch.object(Path, "resolve", side_effect=OSError("device gone")):
            guard.mark(fake_path)
            assert guard.is_loop(fake_path) is True


# ---------------------------------------------------------------------------
# 线程安全
# ---------------------------------------------------------------------------

class TestThreadSafety:
    def test_concurrent_mark_and_is_loop(self, tmp_path: Path) -> None:
        """多线程并发 mark + is_loop 不报错。"""
        guard = LoopGuard(ttl_seconds=5.0)
        errors: list[Exception] = []

        def worker(idx: int) -> None:
            try:
                f = tmp_path / f"t{idx}.txt"
                f.write_text("x")
                for _ in range(50):
                    guard.mark(f)
                    guard.is_loop(f)
                    guard.clear_expired()
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []


# ---------------------------------------------------------------------------
# 集成：callback 中 is_loop 过滤
# ---------------------------------------------------------------------------

class TestCallbackIntegration:
    def test_is_loop_filter_in_callback(self, tmp_path: Path) -> None:
        """模拟 watcher callback：is_loop 为 True 时事件被丢弃。"""
        guard = LoopGuard(ttl_seconds=5.0)
        received: list[Path] = []

        def callback(path: Path) -> None:
            if guard.is_loop(path):
                return
            received.append(path)

        target = tmp_path / "sync_target.txt"
        target.write_text("x")

        # 模拟同步前 mark
        guard.mark(target)

        # 模拟 watcher 触发回声事件
        callback(target)
        assert len(received) == 0

        # 未 mark 的路径正常通过
        other = tmp_path / "user_edit.txt"
        other.write_text("y")
        callback(other)
        assert len(received) == 1


# ---------------------------------------------------------------------------
# 跨侧回声：模拟双向同步真实场景
# ---------------------------------------------------------------------------

class TestCrossSideEcho:
    def test_mark_target_side_is_loop_on_echo(self, tmp_path: Path) -> None:
        """双向同步回声场景：mark B 侧目标路径，B 侧 watcher 回声时 is_loop 返回 True。

        模拟：A/file.txt 修改 → 同步写入 B/file.txt → mark(B/file.txt)
              → B watcher 检测到 B/file.txt 变化 → is_loop(B/file.txt) == True
        """
        guard = LoopGuard(ttl_seconds=5.0)
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        src_file = folder_a / "file.txt"
        src_file.write_text("hello")
        target_file = folder_b / "file.txt"
        target_file.write_text("hello")

        # 模拟 _run_task 中 mark 目标路径（B 侧）
        guard.mark(target_file)

        # 模拟 B 侧 watcher 触发回声事件
        assert guard.is_loop(target_file) is True

        # A 侧源路径不应被误判为回声
        assert guard.is_loop(src_file) is False

    def test_mark_source_side_does_not_catch_echo(self, tmp_path: Path) -> None:
        """反向验证：mark 源路径（错误做法）无法捕获 B 侧回声。

        此测试证明 B1 修复的必要性：mark src_path 时 is_loop(target) 返回 False。
        """
        guard = LoopGuard(ttl_seconds=5.0)
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        src_file = folder_a / "file.txt"
        src_file.write_text("hello")
        target_file = folder_b / "file.txt"
        target_file.write_text("hello")

        # 错误做法：mark 源路径
        guard.mark(src_file)

        # B 侧回声无法被检测到
        assert guard.is_loop(target_file) is False

    def test_reverse_direction_b_to_a(self, tmp_path: Path) -> None:
        """B→A 方向同步：mark A 侧目标路径，A 侧 watcher 回声时 is_loop 返回 True。"""
        guard = LoopGuard(ttl_seconds=5.0)
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        src_file = folder_b / "data.txt"
        src_file.write_text("data")
        target_file = folder_a / "data.txt"
        target_file.write_text("data")

        # B→A 同步：mark A 侧目标
        guard.mark(target_file)

        assert guard.is_loop(target_file) is True
        assert guard.is_loop(src_file) is False

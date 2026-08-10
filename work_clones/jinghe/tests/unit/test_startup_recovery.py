"""tests/unit/test_startup_recovery.py — 启动恢复逻辑测试。"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.comparator import Comparator, DiffResult, FileMetadata, FolderScanner  # noqa: E402
from src.core.filter import ExcludeFilter  # noqa: E402
from src.state import FailedItem, InProgressItem, PairState, SyncState  # noqa: E402
from src.manager_recovery import ManagerRecoveryMixin  # noqa: E402


# ---------------------------------------------------------------------------
# 辅助：创建一个最小化的 fake manager 来测试 Mixin
# ---------------------------------------------------------------------------

class FakeManager(ManagerRecoveryMixin):
    """最小化 Manager，提供 Mixin 需要的属性和方法。"""

    def __init__(self, state: SyncState, pairs: dict, tmp_path: Path) -> None:
        self.state = state
        self._pairs = pairs
        self._stop_flag = threading.Event()
        self._filter = ExcludeFilter([])
        self._retry_queue = MagicMock()
        self._enqueue_calls: list[tuple[str, Path]] = []

    def _enqueue_event(self, pair_id: str, event: object) -> None:
        self._enqueue_calls.append((pair_id, event.src_path))

    def _source_id(self, pair_id: str, src: Path, folder_a: Path, folder_b: Path) -> str:
        try:
            src.relative_to(folder_b)
            return f"{pair_id}:B"
        except ValueError:
            return f"{pair_id}:A"


def make_pair_state(
    folder_a: str, folder_b: str,
    in_progress: list | None = None,
    pending_failed: list | None = None,
) -> PairState:
    return PairState(
        folder_a=folder_a,
        folder_b=folder_b,
        initial_sync_done=True,
        in_progress=in_progress or [],
        pending_failed=pending_failed or [],
    )


class FakeSyncPair:
    def __init__(self, pair_id: str, folder_a: Path, folder_b: Path, enabled: bool = True):
        self.id = pair_id
        self.folder_a = folder_a
        self.folder_b = folder_b
        self.enabled = enabled
        self.initial_sync_done = True
        self.sync_mode = "auto" if enabled else "disabled"


# ---------------------------------------------------------------------------
# 测试
# ---------------------------------------------------------------------------

class TestRecoverEmpty:
    def test_empty_state_no_error(self, tmp_path: Path) -> None:
        """空 state（无 pair）→ 不报错。"""
        state = SyncState(tmp_path / "state.json")
        state.load()
        mgr = FakeManager(state, {}, tmp_path)
        mgr.recover()  # 不应抛异常

    def test_disabled_pair_skipped(self, tmp_path: Path) -> None:
        """disabled pair → 跳过。"""
        state = SyncState(tmp_path / "state.json")
        state.load()
        pair = FakeSyncPair("p1", tmp_path / "A", tmp_path / "B", enabled=False)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)
        mgr.recover()
        assert mgr._enqueue_calls == []


class TestRecoverInProgress:
    def test_src_not_exists_cleans_up(self, tmp_path: Path) -> None:
        """src 不存在 → 清理 tmp + 移除 state。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        tmp_file = folder_b / "file.tmp"
        tmp_file.write_bytes(b"partial")

        state = SyncState(tmp_path / "state.json")
        state.load()
        state.update_pair("p1", folder_a=str(folder_a), folder_b=str(folder_b))
        state.add_in_progress("p1", InProgressItem(
            src=str(folder_a / "gone.txt"),
            dst=str(folder_b / "gone.txt"),
            tmp=str(tmp_file),
            size=1000,
            offset=500,
            started="2026-05-19 23:00:00",
        ))

        pair = FakeSyncPair("p1", folder_a, folder_b)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)
        result = mgr._recover_in_progress("p1")

        assert result == 0
        assert not tmp_file.exists()

    def test_tmp_not_exists_enqueues_from_scratch(self, tmp_path: Path) -> None:
        """tmp 不存在 → 提交从头复制任务。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        src_file = folder_a / "file.txt"
        src_file.write_bytes(b"hello")

        state = SyncState(tmp_path / "state.json")
        state.load()
        state.update_pair("p1", folder_a=str(folder_a), folder_b=str(folder_b))
        state.add_in_progress("p1", InProgressItem(
            src=str(src_file),
            dst=str(folder_b / "file.txt"),
            tmp=str(folder_b / "file.txt.tmp"),
            size=5,
            offset=0,
            started="2026-05-19 23:00:00",
        ))

        pair = FakeSyncPair("p1", folder_a, folder_b)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)
        result = mgr._recover_in_progress("p1")

        assert result == 1
        assert any(src_file == call[1] for call in mgr._enqueue_calls)

    def test_tmp_oversized_cleans_and_reenqueues(self, tmp_path: Path) -> None:
        """tmp 过大 → 清理 + 从头复制。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        src_file = folder_a / "file.txt"
        src_file.write_bytes(b"hi")  # 2 bytes

        tmp_file = folder_b / "file.txt.tmp"
        tmp_file.write_bytes(b"much bigger content")  # > 2 bytes

        state = SyncState(tmp_path / "state.json")
        state.load()
        state.update_pair("p1", folder_a=str(folder_a), folder_b=str(folder_b))
        state.add_in_progress("p1", InProgressItem(
            src=str(src_file),
            dst=str(folder_b / "file.txt"),
            tmp=str(tmp_file),
            size=2,
            offset=0,
            started="2026-05-19 23:00:00",
        ))

        pair = FakeSyncPair("p1", folder_a, folder_b)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)
        result = mgr._recover_in_progress("p1")

        assert result == 1
        assert not tmp_file.exists()

    def test_tmp_normal_size_enqueues_resume(self, tmp_path: Path) -> None:
        """tmp.size <= src.size → 提交续传任务。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        src_file = folder_a / "big.bin"
        src_file.write_bytes(b"x" * 100)

        tmp_file = folder_b / "big.bin.tmp"
        tmp_file.write_bytes(b"x" * 50)  # 部分写入

        state = SyncState(tmp_path / "state.json")
        state.load()
        state.update_pair("p1", folder_a=str(folder_a), folder_b=str(folder_b))
        state.add_in_progress("p1", InProgressItem(
            src=str(src_file),
            dst=str(folder_b / "big.bin"),
            tmp=str(tmp_file),
            size=100,
            offset=50,
            started="2026-05-19 23:00:00",
        ))

        pair = FakeSyncPair("p1", folder_a, folder_b)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)
        result = mgr._recover_in_progress("p1")

        assert result == 1
        assert any(src_file == call[1] for call in mgr._enqueue_calls)


class TestRecoverPendingFailed:
    def test_pending_failed_added_to_retry_queue(self, tmp_path: Path) -> None:
        """3 条 failed → RetryQueue.add 调用 3 次。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        state = SyncState(tmp_path / "state.json")
        state.load()
        state.update_pair("p1", folder_a=str(folder_a), folder_b=str(folder_b))
        state.update_pair("p1", pending_failed=[
            FailedItem(src=str(folder_a / f"f{i}.txt"), dst=str(folder_b / f"f{i}.txt"),
                       error="PermissionError", retry_count=1, next_retry="2026-05-19 23:00:00")
            for i in range(3)
        ])

        pair = FakeSyncPair("p1", folder_a, folder_b)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)
        result = mgr._recover_pending_failed("p1")

        assert result == 3
        assert mgr._retry_queue.add.call_count == 3

    def test_pending_failed_cleared_after_recovery(self, tmp_path: Path) -> None:
        """恢复后 state 中 pending_failed 为空。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        state = SyncState(tmp_path / "state.json")
        state.load()
        state.update_pair("p1", folder_a=str(folder_a), folder_b=str(folder_b))
        state.update_pair("p1", pending_failed=[
            FailedItem(src=str(folder_a / "x.txt"), dst=str(folder_b / "x.txt"),
                       error="err", retry_count=0, next_retry="2026-05-19 23:00:00")
        ])

        pair = FakeSyncPair("p1", folder_a, folder_b)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)
        mgr._recover_pending_failed("p1")

        pair_state = state.get_pair("p1")
        assert pair_state.pending_failed == []


class TestRecoverOfflineDiff:
    def test_only_in_a_enqueues_copy_to_b(self, tmp_path: Path) -> None:
        """mock Comparator.diff 返回 only_in_a → 提交复制任务。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        state = SyncState(tmp_path / "state.json")
        state.load()
        pair = FakeSyncPair("p1", folder_a, folder_b)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)

        fake_diff = DiffResult(
            only_in_a=["new_file.txt"],
            only_in_b=[],
            both_diff=[],
        )

        with patch.object(FolderScanner, "scan", return_value={}), \
             patch.object(Comparator, "diff", return_value=fake_diff):
            mgr._recover_offline_diff("p1")

        assert any(
            folder_a / "new_file.txt" == call[1]
            for call in mgr._enqueue_calls
        )

    def test_stop_flag_exits_early(self, tmp_path: Path) -> None:
        """stop_flag 设置 → 提前退出不处理。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        state = SyncState(tmp_path / "state.json")
        state.load()
        pair = FakeSyncPair("p1", folder_a, folder_b)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)
        mgr._stop_flag.set()

        with patch.object(FolderScanner, "scan", return_value={}):
            mgr._recover_offline_diff("p1")

        assert mgr._enqueue_calls == []

    def test_both_diff_newer_wins(self, tmp_path: Path) -> None:
        """both_diff → 时间戳新覆盖旧。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        state = SyncState(tmp_path / "state.json")
        state.load()
        pair = FakeSyncPair("p1", folder_a, folder_b)
        mgr = FakeManager(state, {"p1": pair}, tmp_path)

        meta_a = FileMetadata(rel_path="shared.txt", size=10, mtime=200.0, is_dir=False,
                              is_symlink=False, attributes=0)
        meta_b = FileMetadata(rel_path="shared.txt", size=10, mtime=100.0, is_dir=False,
                              is_symlink=False, attributes=0)

        fake_diff = DiffResult(
            only_in_a=[],
            only_in_b=[],
            both_diff=[("shared.txt", meta_a, meta_b)],
        )

        with patch.object(FolderScanner, "scan", return_value={}), \
             patch.object(Comparator, "diff", return_value=fake_diff):
            mgr._recover_offline_diff("p1")

        # A 更新 → 从 A 复制到 B
        assert any(
            folder_a / "shared.txt" == call[1]
            for call in mgr._enqueue_calls
        )


class TestMultiPairRecovery:
    def test_multi_pair_independent(self, tmp_path: Path) -> None:
        """多 pair 恢复互不干扰。"""
        state = SyncState(tmp_path / "state.json")
        state.load()

        pairs = {}
        for i in range(3):
            fa = tmp_path / f"A{i}"
            fb = tmp_path / f"B{i}"
            fa.mkdir()
            fb.mkdir()
            pair_id = f"pair{i}"
            state.update_pair(pair_id, folder_a=str(fa), folder_b=str(fb))
            src = fa / "file.txt"
            src.write_bytes(b"data")
            state.add_in_progress(pair_id, InProgressItem(
                src=str(src), dst=str(fb / "file.txt"),
                tmp=str(fb / "file.txt.tmp"),
                size=4, offset=0, started="2026-05-19 23:00:00",
            ))
            pairs[pair_id] = FakeSyncPair(pair_id, fa, fb)

        mgr = FakeManager(state, pairs, tmp_path)

        with patch.object(FolderScanner, "scan", return_value={}), \
             patch.object(Comparator, "diff", return_value=DiffResult([], [], [])):
            mgr.recover()

        # 等待后台线程完成
        time.sleep(0.5)

        # 每个 pair 都有 1 个 in_progress 入队
        assert len(mgr._enqueue_calls) == 3

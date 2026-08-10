"""High-level sync manager orchestration."""

from __future__ import annotations

import copy
import itertools
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from queue import PriorityQueue
from typing import Callable, Optional

from src.config import Config
from src.core.conflict import ConflictInfo, ConflictResolver, Resolution
from src.core.filter import ExcludeFilter
from src.core.loop_guard import LoopGuard
from src.core.syncer import Syncer
from src.core.watcher import FileEvent, FolderWatcher
from src.manager_executor import ManagerExecutor
from src.manager_recovery import ManagerRecoveryMixin
from src.manager_runtime import ManagerRuntimeMixin
from src.retry_queue import RetryQueue
from src.state import SyncState

logger = logging.getLogger(__name__)


SYNC_MODE_AUTO: str = "auto"
SYNC_MODE_MANUAL: str = "manual"
SYNC_MODE_DISABLED: str = "disabled"
VALID_SYNC_MODES: frozenset[str] = frozenset({SYNC_MODE_AUTO, SYNC_MODE_MANUAL, SYNC_MODE_DISABLED})


@dataclass
class SyncPair:
    """同步对元数据。"""

    id: str
    folder_a: Path
    folder_b: Path
    enabled: bool = True
    initial_sync_done: bool = False
    sync_mode: str = SYNC_MODE_AUTO


@dataclass(order=True)
class SyncTask:
    """优先级任务。"""

    priority: int
    seq: int
    pair_id: str = field(compare=False)
    event: FileEvent = field(compare=False)


@dataclass
class SyncStats:
    """运行时统计。"""

    today_count: int = 0
    last_sync: str = ""
    success: int = 0
    failed: int = 0
    skipped: int = 0


class SyncManager(ManagerRuntimeMixin, ManagerRecoveryMixin):
    """单组同步对的完整生命周期管理器。"""

    QUEUE_MAXSIZE: int = 10000
    SHUTDOWN_DEFAULT_TIMEOUT: float = 3.0
    PRIORITY_DELETE: int = 0
    PRIORITY_RENAME: int = 1
    PRIORITY_SMALL: int = 2
    PRIORITY_MEDIUM: int = 3
    PRIORITY_LARGE: int = 4
    SMALL_THRESHOLD: int = 1 * 1024 * 1024
    MEDIUM_THRESHOLD: int = 100 * 1024 * 1024

    def __init__(
        self,
        config: Config,
        state: SyncState,
        conflict_callback: Optional[Callable[[ConflictInfo], Resolution]] = None,
        status_callback: Optional[Callable[[SyncStats], None]] = None,
    ) -> None:
        """初始化同步管理器。"""
        self.config = config
        self.state = state
        self.status_callback = status_callback
        self._lock = threading.RLock()
        self._stats_lock = threading.Lock()
        self._stop_flag = threading.Event()
        self._queue: PriorityQueue[SyncTask] = PriorityQueue(self.QUEUE_MAXSIZE)
        self._seq = itertools.count()
        self._pairs: dict[str, SyncPair] = {}
        self._watchers: dict[str, tuple[FolderWatcher, FolderWatcher]] = {}
        self._futures: set[Future[str]] = set()
        self._dispatch_thread: threading.Thread | None = None
        self._executor: ThreadPoolExecutor | None = None
        self._stats = SyncStats()
        self._filter = ExcludeFilter(config.get("exclude.patterns", []))
        self._syncer = Syncer(self._delete_strategy(), self._chunk_size())
        self._resolver = ConflictResolver(self._strategy(), conflict_callback)
        self._retry_queue: RetryQueue = RetryQueue()
        self._worker = ManagerExecutor(
            self._syncer, state, self._resolver, self._stop_flag, self._record_failed,
            retry_queue=self._retry_queue,
        )
        self._loop_guard = LoopGuard()

    def start(self) -> None:
        """启动调度线程和 worker 线程池。"""
        with self._lock:
            if self.is_running():
                raise RuntimeError("SyncManager has already started")
            self._stop_flag.clear()
            self._executor = ThreadPoolExecutor(max_workers=self._max_workers())
            self._dispatch_thread = threading.Thread(
                target=self._dispatch_loop, name="sync-manager", daemon=True
            )
            self._dispatch_thread.start()
        self._load_pairs_from_state()

    def shutdown(self, timeout: float = SHUTDOWN_DEFAULT_TIMEOUT) -> None:
        """优雅关闭。"""
        with self._lock:
            watchers = list(self._watchers.values())
            thread = self._dispatch_thread
            executor = self._executor
            futures = set(self._futures)
            self._stop_flag.set()
        for pair_watchers in watchers:
            self._stop_watchers(pair_watchers)
        if thread is not None:
            thread.join(timeout)
        wait(futures, timeout=timeout)
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)
        self.state.save()
        with self._lock:
            self._dispatch_thread = None
            self._executor = None
            self._futures.clear()

    def add_pair(self, folder_a: Path, folder_b: Path, sync_mode: str = SYNC_MODE_AUTO) -> str:
        """添加同步对。

        Args:
            folder_a: 文件夹 A 路径。
            folder_b: 文件夹 B 路径。
            sync_mode: 同步模式（"auto"/"manual"/"disabled"）。
        """
        folder_a = folder_a.resolve()
        folder_b = folder_b.resolve()
        if not folder_a.is_dir() or not folder_b.is_dir():
            raise ValueError("Both sync folders must exist")
        if sync_mode not in VALID_SYNC_MODES:
            raise ValueError(f"Invalid sync_mode: {sync_mode}")
        pair_id = self._pair_id(folder_a, folder_b)
        with self._lock:
            if pair_id in self._pairs:
                return pair_id
            pair_state = self.state.get_pair(pair_id)
            initial_done = bool(pair_state and pair_state.initial_sync_done)
            if pair_state is None:
                self.state.update_pair(
                    pair_id, folder_a=str(folder_a), folder_b=str(folder_b),
                    sync_mode=sync_mode,
                )
            else:
                self.state.update_pair(pair_id, sync_mode=sync_mode)
            enabled = sync_mode == SYNC_MODE_AUTO
            self._pairs[pair_id] = SyncPair(
                pair_id, folder_a, folder_b, enabled, initial_done, sync_mode,
            )
            if enabled:
                self._watchers[pair_id] = self._make_watchers(pair_id, folder_a, folder_b)
                if self._mode() != "manual":
                    self._start_watchers(self._watchers[pair_id])
                    if not initial_done:
                        self._start_initial_sync(pair_id)
        return pair_id

    def remove_pair(self, pair_id: str) -> None:
        """移除同步对：停 watcher，从 state 删除。"""
        with self._lock:
            pair_watchers = self._watchers.pop(pair_id, None)
            self._pairs.pop(pair_id, None)
            self._state_remove_pair(pair_id)
        if pair_watchers is not None:
            self._stop_watchers(pair_watchers)
        self.state.save_async()

    def get_pairs(self) -> list[SyncPair]:
        """返回当前所有同步对。"""
        with self._lock:
            return copy.deepcopy(list(self._pairs.values()))

    def pause_all(self) -> None:
        """暂停所有 watcher，新事件不再入队。"""
        for pair_watchers in list(self._watchers.values()):
            pair_watchers[0].pause()
            pair_watchers[1].pause()

    def resume_all(self) -> None:
        """恢复所有 watcher。"""
        for pair_watchers in list(self._watchers.values()):
            pair_watchers[0].resume()
            pair_watchers[1].resume()

    def pause_pair(self, pair_id: str) -> None:
        """暂停指定同步对的 watcher。

        Args:
            pair_id: 同步对标识。

        Raises:
            KeyError: pair_id 不存在时。
        """
        with self._lock:
            if pair_id not in self._pairs:
                raise KeyError(pair_id)
            pair_watchers = self._watchers[pair_id]
        pair_watchers[0].pause()
        pair_watchers[1].pause()

    def resume_pair(self, pair_id: str) -> None:
        """恢复指定同步对的 watcher。

        Args:
            pair_id: 同步对标识。

        Raises:
            KeyError: pair_id 不存在时。
        """
        with self._lock:
            if pair_id not in self._pairs:
                raise KeyError(pair_id)
            pair_watchers = self._watchers[pair_id]
        pair_watchers[0].resume()
        pair_watchers[1].resume()

    def restart_watcher(self, pair_id: str) -> None:
        """重建指定同步对的 watcher。

        Args:
            pair_id: 同步对标识。

        Raises:
            KeyError: pair_id 不存在时。
        """
        with self._lock:
            if pair_id not in self._pairs:
                raise KeyError(pair_id)
            pair = self._pairs[pair_id]
            old_watchers = self._watchers.pop(pair_id, None)

        if old_watchers is not None:
            self._stop_watchers(old_watchers)

        new_watchers: tuple[FolderWatcher, FolderWatcher] | None = None
        try:
            with self._lock:
                if pair_id not in self._pairs:
                    raise KeyError(pair_id)
                new_watchers = self._make_watchers(pair_id, pair.folder_a, pair.folder_b)
                self._watchers[pair_id] = new_watchers
                self._start_watchers(new_watchers)
        except Exception:
            if new_watchers is not None:
                self._stop_watchers(new_watchers)
            with self._lock:
                if pair_id in self._pairs and old_watchers is not None:
                    self._watchers[pair_id] = old_watchers
            raise

    def trigger_manual_sync(self, pair_id: str) -> None:
        """手动触发一次全量比对同步。"""
        with self._lock:
            if pair_id not in self._pairs:
                raise KeyError(pair_id)
        self._start_initial_sync(pair_id)

    def start_pair(self, pair_id: str) -> None:
        """手动启动一个同步对（用于手动模式的对）。

        Args:
            pair_id: 同步对标识。

        Raises:
            KeyError: pair_id 不存在时。
        """
        with self._lock:
            if pair_id not in self._pairs:
                raise KeyError(pair_id)
            pair = self._pairs[pair_id]
            if pair_id in self._watchers:
                return  # 已在运行
            pair.enabled = True
            self._watchers[pair_id] = self._make_watchers(pair_id, pair.folder_a, pair.folder_b)
            if self._mode() != "manual":
                self._start_watchers(self._watchers[pair_id])
                if not pair.initial_sync_done:
                    self._start_initial_sync(pair_id)

    def stop_pair(self, pair_id: str) -> None:
        """停止一个同步对（暂停 watcher 并移除）。

        Args:
            pair_id: 同步对标识。

        Raises:
            KeyError: pair_id 不存在时。
        """
        with self._lock:
            if pair_id not in self._pairs:
                raise KeyError(pair_id)
            pair = self._pairs[pair_id]
            pair.enabled = False
            pair_watchers = self._watchers.pop(pair_id, None)
        if pair_watchers is not None:
            self._stop_watchers(pair_watchers)

    def set_sync_mode(self, pair_id: str, mode: str) -> None:
        """设置同步对的同步模式并持久化。

        Args:
            pair_id: 同步对标识。
            mode: "auto"/"manual"/"disabled"。

        Raises:
            KeyError: pair_id 不存在时。
            ValueError: mode 无效时。
        """
        if mode not in VALID_SYNC_MODES:
            raise ValueError(f"Invalid sync_mode: {mode}")
        with self._lock:
            if pair_id not in self._pairs:
                raise KeyError(pair_id)
            pair = self._pairs[pair_id]
            pair.sync_mode = mode
            self.state.update_pair(pair_id, sync_mode=mode)
        self.state.save_async()

    def is_running(self) -> bool:
        """调度线程是否在运行。"""
        thread = self._dispatch_thread
        return thread is not None and thread.is_alive() and not self._stop_flag.is_set()

    def get_stats(self) -> SyncStats:
        """获取运行时统计快照。"""
        with self._stats_lock:
            return copy.deepcopy(self._stats)

    def _make_task(self, pair_id: str, event: FileEvent) -> SyncTask:
        return SyncTask(self._priority(event), next(self._seq), pair_id, event)

    def _load_pairs_from_state(self) -> None:
        """从持久化状态恢复所有同步对到内存。

        sync_mode="auto" 的对自动启动 watcher；其余只注册不启动。
        """
        state_pairs = self.state.get_all_pairs()
        for pair_id, pair_state in state_pairs.items():
            if pair_id in self._pairs:
                continue
            folder_a = Path(pair_state.folder_a)
            folder_b = Path(pair_state.folder_b)
            if not folder_a.is_dir() or not folder_b.is_dir():
                logger.warning(
                    "跳过无效同步对 %s：路径不存在 (%s, %s)",
                    pair_id, folder_a, folder_b,
                )
                continue
            sync_mode = pair_state.sync_mode
            enabled = sync_mode == SYNC_MODE_AUTO
            pair = SyncPair(
                pair_id, folder_a, folder_b, enabled,
                pair_state.initial_sync_done, sync_mode,
            )
            with self._lock:
                self._pairs[pair_id] = pair
                if enabled:
                    self._watchers[pair_id] = self._make_watchers(
                        pair_id, folder_a, folder_b,
                    )
                    if self._mode() != "manual":
                        self._start_watchers(self._watchers[pair_id])
                        if not pair.initial_sync_done:
                            self._start_initial_sync(pair_id)

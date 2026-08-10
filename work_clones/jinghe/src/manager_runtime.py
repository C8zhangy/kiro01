"""Private runtime helpers for SyncManager."""

from __future__ import annotations

import copy
import hashlib
import logging
import threading
import time
from pathlib import Path
from queue import Empty, Full

from src.core.comparator import Comparator, FolderScanner
from src.core.watcher import FileEvent, FolderWatcher
from src.utils.system import is_slow_disk, low_priority_context
from src.utils.timestamp import now_str

logger = logging.getLogger(__name__)


class ManagerRuntimeMixin:
    def _dispatch_loop(self) -> None:
        last_clear = time.time()
        with low_priority_context():
            while not self._stop_flag.is_set():
                try:
                    task = self._queue.get(timeout=0.1)
                except Empty:
                    # 每 60 秒清理一次过期 loop_guard 标记
                    if time.time() - last_clear >= 60:
                        self._loop_guard.clear_expired()
                        last_clear = time.time()
                    continue
                executor = self._executor
                if executor is not None:
                    future = executor.submit(self._run_task, task)
                    self._track_future(future)
                self._queue.task_done()

    def _run_task(self, task: object) -> str:
        pair = self._pairs.get(task.pair_id)
        if pair is None or not pair.enabled:
            status = "skipped"
        else:
            target = self._target_watcher(task.pair_id, task.event)
            target.pause()
            try:
                # 标记目标侧路径（非源路径），防止同步写入触发回环
                target_path = self._calc_target_path(task.event, pair.folder_a, pair.folder_b)
                if target_path is not None:
                    self._loop_guard.mark(target_path)
                status = self._worker.execute(
                    task.pair_id, task.event, pair.folder_a, pair.folder_b
                )
            finally:
                time.sleep(0.5)
                target.resume()
        self._update_stats(status)
        return status

    def _calc_target_path(
        self, event: FileEvent, folder_a: Path, folder_b: Path
    ) -> Path | None:
        """计算同步目标侧路径（用于 LoopGuard 标记）。

        Args:
            event: 触发同步的文件事件。
            folder_a: 同步对 A 侧根目录。
            folder_b: 同步对 B 侧根目录。

        Returns:
            目标侧绝对路径，或 None（路径无法计算时）。
        """
        try:
            if event.source_id.endswith(":A"):
                rel = event.src_path.relative_to(folder_a)
                return folder_b / rel
            else:
                rel = event.src_path.relative_to(folder_b)
                return folder_a / rel
        except ValueError:
            logger.debug("LoopGuard: 无法计算目标路径 %r", event.src_path)
            return None

    def _initial_sync(self, pair_id: str) -> None:
        pair = self._pairs[pair_id]
        self.pause_all()
        try:
            diff = Comparator.diff(
                FolderScanner(pair.folder_a, self._filter).scan(),
                FolderScanner(pair.folder_b, self._filter).scan(),
            )
            self._copy_missing(pair_id, pair.folder_a, pair.folder_b, diff.only_in_a)
            self._copy_missing(pair_id, pair.folder_b, pair.folder_a, diff.only_in_b)
            for rel_path, _, _ in diff.both_diff:
                status = self._worker.resolve_conflict(
                    pair_id, rel_path, pair.folder_a, pair.folder_b
                )
                self._update_stats(status)
            pair.initial_sync_done = True
            self.state.update_pair(pair_id, initial_sync_done=True, last_full_scan=now_str())
            self.state.save_async()
        finally:
            self.resume_all()

    def _copy_missing(
        self, pair_id: str, source_root: Path, target_root: Path, paths: list[str]
    ) -> None:
        for rel_path in paths:
            if self._stop_flag.is_set():
                return
            status = self._worker.copy_path(
                pair_id, source_root / rel_path, target_root / rel_path
            )
            self._update_stats(status)

    def _enqueue_event(self, pair_id: str, event: FileEvent) -> None:
        try:
            self._queue.put_nowait(self._make_task(pair_id, event))
        except Full:
            logger.warning("同步队列已满，丢弃事件：%r", event.src_path)

    def _priority(self, event: FileEvent) -> int:
        if event.type == "deleted":
            return self.PRIORITY_DELETE
        if event.type == "moved":
            return self.PRIORITY_RENAME
        try:
            size = event.src_path.stat().st_size
        except OSError:
            return self.PRIORITY_SMALL
        if size < self.SMALL_THRESHOLD:
            return self.PRIORITY_SMALL
        if size < self.MEDIUM_THRESHOLD:
            return self.PRIORITY_MEDIUM
        return self.PRIORITY_LARGE

    def _target_watcher(self, pair_id: str, event: FileEvent) -> FolderWatcher:
        watchers = self._watchers[pair_id]
        if event.source_id.endswith(":B"):
            return watchers[0]
        return watchers[1]

    def _update_stats(self, status: str) -> None:
        with self._stats_lock:
            self._stats.today_count += 1
            self._stats.last_sync = now_str()
            if status == "success":
                self._stats.success += 1
            elif status == "failed":
                self._stats.failed += 1
            else:
                self._stats.skipped += 1
            snapshot = copy.deepcopy(self._stats)
        if self.status_callback is not None:
            self.status_callback(snapshot)

    def _make_watchers(
        self, pair_id: str, folder_a: Path, folder_b: Path
    ) -> tuple[FolderWatcher, FolderWatcher]:
        def _callback(event: FileEvent) -> None:
            if self._loop_guard.is_loop(event.src_path):
                logger.debug("LoopGuard: 丢弃回声事件 %r", event.src_path)
                return
            self._enqueue_event(pair_id, event)

        return (
            FolderWatcher(folder_a, f"{pair_id}:A", _callback, self._filter),
            FolderWatcher(folder_b, f"{pair_id}:B", _callback, self._filter),
        )

    def _start_watchers(self, pair_watchers: tuple[FolderWatcher, FolderWatcher]) -> None:
        for watcher in pair_watchers:
            watcher.start()

    def _stop_watchers(self, pair_watchers: tuple[FolderWatcher, FolderWatcher]) -> None:
        pair_watchers[0].stop()
        pair_watchers[1].stop()

    def _start_initial_sync(self, pair_id: str) -> None:
        thread = threading.Thread(target=self._initial_sync, args=(pair_id,), daemon=True)
        thread.start()

    def _track_future(self, future: object) -> None:
        with self._lock:
            self._futures.add(future)
        future.add_done_callback(lambda done: self._futures.discard(done))

    def _state_pairs_snapshot(self) -> dict[str, object]:
        with self.state._lock:
            return copy.deepcopy(self.state._pairs)

    def _state_remove_pair(self, pair_id: str) -> None:
        with self.state._lock:
            self.state._pairs.pop(pair_id, None)

    def _source_id(self, pair_id: str, src: Path, folder_a: Path, folder_b: Path) -> str:
        try:
            src.relative_to(folder_b)
            return f"{pair_id}:B"
        except ValueError:
            return f"{pair_id}:A"

    def _pair_id(self, folder_a: Path, folder_b: Path) -> str:
        payload = f"{folder_a}|{folder_b}".encode("utf-8")
        return hashlib.sha1(payload).hexdigest()[:12]

    def _mode(self) -> str:
        return str(self.config.get("sync.mode", "auto"))

    def _strategy(self) -> str:
        return str(self.config.get("sync.conflict_strategy", "timestamp"))

    def _delete_strategy(self) -> str:
        return str(self.config.get("delete.strategy", "recycle"))

    def _chunk_size(self) -> int:
        return int(self.config.get("sync.chunk_size", 4 * 1024 * 1024))

    def _max_workers(self) -> int:
        return int(self.config.get("sync.max_concurrent_copies", 2))

    def _effective_workers(self, target_path: Path) -> int:
        """返回目标路径对应的有效并发数。慢盘限制为 1。

        Args: target_path: 同步目标路径。
        Returns: 有效并发 worker 数。
        """
        if is_slow_disk(target_path):
            return 1
        return self._max_workers()

    def _record_failed(self, message: str) -> None:
        logger.error("同步失败：%s", message)

"""Worker-side task execution for SyncManager."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from threading import Event, Lock
from typing import Callable, Optional, TYPE_CHECKING

from src.core.comparator import Comparator, FileMetadata
from src.core.conflict import ConflictInfo, ConflictResolver, Resolution
from src.core.syncer import SyncResult, Syncer
from src.core.watcher import FileEvent
from src.state import FailedItem, InProgressItem, SyncState
from src.utils.timestamp import now_str

# 延迟导入避免循环依赖；运行时由 SyncManager 注入
if TYPE_CHECKING:
    from src.retry_queue import RetryQueue

logger = logging.getLogger(__name__)


class ManagerExecutor:
    """执行单个同步任务。"""

    def __init__(
        self,
        syncer: Syncer,
        state: SyncState,
        resolver: ConflictResolver,
        stop_flag: Event,
        record_failed: Callable[[str], None],
        retry_queue: "Optional[RetryQueue]" = None,
    ) -> None:
        """初始化任务执行器。"""
        self.syncer = syncer
        self.state = state
        self.resolver = resolver
        self.stop_flag = stop_flag
        self.record_failed = record_failed
        self.retry_queue = retry_queue
        self._copy_locks: dict[str, Lock] = {}
        self._copy_locks_guard = Lock()

    def execute(
        self,
        pair_id: str,
        event: FileEvent,
        folder_a: Path,
        folder_b: Path,
    ) -> str:
        """执行任务，返回 success/failed/skipped。"""
        try:
            source_root, target_root = self._roots(event, folder_a, folder_b)
            source_path = event.src_path
            target_path = self._target_path(source_path, source_root, target_root)
            if event.type == "deleted":
                return self._delete_target(target_path)
            if event.type == "moved" and event.dest_path is not None:
                return self._move_target(pair_id, event, source_root, target_root, target_path)
            if event.is_directory:
                return self._ensure_directory(source_path, target_path)
            return self._copy_or_resolve(pair_id, source_path, target_path, folder_a, folder_b)
        except Exception as exc:
            logger.error("同步任务失败：%r | %s", event.src_path, exc)
            self._record_failed(pair_id, event.src_path, "", exc)
            return "failed"

    def copy_path(self, pair_id: str, source_path: Path, target_path: Path) -> str:
        """复制单个路径，用于首次同步。"""
        try:
            if source_path.is_dir():
                return self._result_status(self.syncer.make_dir(target_path))
            if source_path.is_symlink():
                return self._result_status(self.syncer.copy_symlink(source_path, target_path))
            return self._copy_file(pair_id, source_path, target_path)
        except Exception as exc:
            logger.error("首次同步复制失败：%r -> %r | %s", source_path, target_path, exc)
            self._record_failed(pair_id, source_path, str(target_path), exc)
            return "failed"

    def resolve_conflict(
        self,
        pair_id: str,
        rel_path: str,
        folder_a: Path,
        folder_b: Path,
    ) -> str:
        """按冲突策略处理同名差异文件。"""
        file_a = folder_a / rel_path
        file_b = folder_b / rel_path
        conflict = ConflictInfo(
            rel_path=rel_path,
            file_a=file_a,
            file_b=file_b,
            meta_a=self._metadata(file_a, rel_path),
            meta_b=self._metadata(file_b, rel_path),
            reason="both_modified",
        )
        resolution = self.resolver.resolve(conflict)
        if resolution == Resolution.KEEP_A:
            return self.copy_path(pair_id, file_a, file_b)
        if resolution == Resolution.KEEP_B:
            return self.copy_path(pair_id, file_b, file_a)
        if resolution == Resolution.KEEP_BOTH:
            return self.copy_path(pair_id, file_a, self._conflict_path(file_b))
        return "skipped"

    def _copy_or_resolve(
        self,
        pair_id: str,
        source_path: Path,
        target_path: Path,
        folder_a: Path,
        folder_b: Path,
    ) -> str:
        if not source_path.exists():
            return "skipped"
        if not target_path.exists():
            return self.copy_path(pair_id, source_path, target_path)
        if self._quick_equal(source_path, target_path):
            return "skipped"
        rel_path = self._relative_to_pair(source_path, folder_a, folder_b)
        return self.resolve_conflict(pair_id, rel_path, folder_a, folder_b)

    def _copy_file(self, pair_id: str, source_path: Path, target_path: Path) -> str:
        with self._copy_lock(target_path):
            if target_path.exists() and self._quick_equal(source_path, target_path):
                return "skipped"
            item = self._in_progress_item(source_path, target_path)
            self.state.add_in_progress(pair_id, item)
            try:
                result = self.syncer.copy_file(source_path, target_path, self.stop_flag)
            except PermissionError as exc:
                self.state.remove_in_progress(pair_id, str(source_path))
                if self.retry_queue is not None:
                    self.retry_queue.add(pair_id, source_path, target_path, "copy", exc)
                    logger.info("文件被占用，已加入重试队列：%s", source_path)
                else:
                    self._record_failed(pair_id, source_path, str(target_path), exc)
                return "failed"
            if result.success:
                self.state.remove_in_progress(pair_id, str(source_path))
                self.state.save_async()
                return "success"
            self.state.update_offset(pair_id, str(source_path), result.offset)
            self.state.save_async()
            if result.partial:
                return "skipped"
            # 检查是否为 PermissionError（通过 result.error）
            if result.error is not None and isinstance(result.error, PermissionError):
                if self.retry_queue is not None:
                    self.retry_queue.add(
                        pair_id, source_path, target_path, "copy", result.error
                    )
                    logger.info("文件被占用（result），已加入重试队列：%s", source_path)
                    return "failed"
            self._record_failed(pair_id, source_path, str(target_path), result.error)
            return "failed"

    def _move_target(
        self,
        pair_id: str,
        event: FileEvent,
        source_root: Path,
        target_root: Path,
        old_target: Path,
    ) -> str:
        new_target = self._target_path(event.dest_path, source_root, target_root)
        if old_target.exists():
            return self._result_status(self.syncer.rename(old_target, new_target))
        if event.dest_path.exists():
            return self.copy_path(pair_id, event.dest_path, new_target)
        return "skipped"

    def _delete_target(self, target_path: Path) -> str:
        if not target_path.exists():
            return "skipped"
        if target_path.is_dir():
            return self._result_status(self.syncer.remove_dir(target_path, recursive=True))
        return self._result_status(self.syncer.delete_file(target_path))

    def _ensure_directory(self, source_path: Path, target_path: Path) -> str:
        if not source_path.exists():
            return "skipped"
        return self._result_status(self.syncer.make_dir(target_path))

    def _roots(self, event: FileEvent, folder_a: Path, folder_b: Path) -> tuple[Path, Path]:
        if event.source_id.endswith(":B") or self._is_relative_to(event.src_path, folder_b):
            return folder_b, folder_a
        return folder_a, folder_b

    def _target_path(self, source_path: Path, source_root: Path, target_root: Path) -> Path:
        return target_root / source_path.relative_to(source_root)

    def _quick_equal(self, source_path: Path, target_path: Path) -> bool:
        return Comparator.quick_equal(
            self._metadata(source_path, source_path.name),
            self._metadata(target_path, target_path.name),
        )

    def _metadata(self, path: Path, rel_path: str) -> FileMetadata:
        stat_result = path.lstat()
        return FileMetadata(
            rel_path=rel_path,
            size=0 if path.is_dir() else stat_result.st_size,
            mtime=stat_result.st_mtime,
            is_dir=path.is_dir(),
            is_symlink=path.is_symlink(),
            attributes=getattr(stat_result, "st_file_attributes", 0),
        )

    def _relative_to_pair(self, path: Path, folder_a: Path, folder_b: Path) -> str:
        root = folder_a if self._is_relative_to(path, folder_a) else folder_b
        return path.relative_to(root).as_posix()

    def _in_progress_item(self, source_path: Path, target_path: Path) -> InProgressItem:
        return InProgressItem(
            src=str(source_path),
            dst=str(target_path),
            tmp=str(target_path) + self.syncer.TMP_SUFFIX,
            size=source_path.stat().st_size,
            offset=0,
            started=now_str(),
        )

    def _record_failed(
        self,
        pair_id: str,
        source_path: Path,
        target: str,
        error: Exception | None,
    ) -> None:
        pair = self.state.get_pair(pair_id)
        if pair is None:
            return
        pair.pending_failed.append(
            FailedItem(str(source_path), target, str(error), 0, now_str())
        )
        self.state.update_pair(pair_id, pending_failed=pair.pending_failed)
        self.state.save_async()
        self.record_failed(str(error))

    def _copy_lock(self, target_path: Path) -> Lock:
        key = str(target_path)
        with self._copy_locks_guard:
            if key not in self._copy_locks:
                self._copy_locks[key] = Lock()
            return self._copy_locks[key]

    def _result_status(self, result: SyncResult) -> str:
        if result.success:
            return "success"
        if result.partial:
            return "skipped"
        return "failed"

    def _conflict_path(self, path: Path) -> Path:
        stamp = str(int(time.time()))
        return path.with_name(f"{path.stem}.conflict-{stamp}{path.suffix}")

    def _is_relative_to(self, path: Path, root: Path) -> bool:
        try:
            path.relative_to(root)
            return True
        except ValueError:
            return False

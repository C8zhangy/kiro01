"""启动恢复逻辑：断点续传 + 失败重试 + 离线差异。"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from src.core.comparator import Comparator, FolderScanner
from src.core.watcher import FileEvent
from src.state import FailedItem

logger = logging.getLogger(__name__)


class ManagerRecoveryMixin:
    """SyncManager 恢复功能的 Mixin。"""

    def recover(self) -> None:
        """启动恢复：断点续传 + 失败重试 + 离线差异。

        调用时机：start() 之后、watcher 启动之前。
        不阻塞主线程，离线差异在后台线程中执行。
        仅恢复 sync_mode="auto" 且 enabled 的同步对。
        """
        for pair_id, pair in list(self._pairs.items()):
            if not pair.enabled or pair.sync_mode != "auto":
                logger.debug("recover: 跳过非自动同步对 %s (mode=%s)", pair_id, pair.sync_mode)
                continue
            count_ip = self._recover_in_progress(pair_id)
            count_pf = self._recover_pending_failed(pair_id)
            logger.info(
                "recover: pair=%s, in_progress=%d, pending_failed=%d",
                pair_id, count_ip, count_pf,
            )
            # 离线差异在后台线程执行
            thread = threading.Thread(
                target=self._recover_offline_diff,
                args=(pair_id,),
                daemon=True,
                name=f"recover-diff-{pair_id[:8]}",
            )
            thread.start()

    def _recover_in_progress(self, pair_id: str) -> int:
        """恢复 in_progress 条目（断点续传 or 重头复制）。

        Args:
            pair_id: 同步对 ID。

        Returns:
            提交的恢复任务数。
        """
        pair_state = self.state.get_pair(pair_id)
        if pair_state is None:
            return 0

        submitted = 0
        for item in pair_state.in_progress:
            src = Path(item.src)
            tmp = Path(item.tmp)

            if not src.exists():
                # 源文件不存在 → 清理残留 tmp + 移除 state 条目
                self._cleanup_tmp(tmp)
                self.state.remove_in_progress(pair_id, item.src)
                logger.info("recover: 源文件不存在，清理残留 %s", item.src)
                continue

            if not tmp.exists():
                # tmp 不存在 → 提交从头复制任务
                self._enqueue_recovery_event(pair_id, src)
                self.state.remove_in_progress(pair_id, item.src)
                submitted += 1
                continue

            try:
                tmp_size = tmp.stat().st_size
            except OSError:
                tmp_size = 0

            src_size = item.size
            if tmp_size > src_size:
                # tmp 大于源 → 无效残留，清理后从头复制
                self._cleanup_tmp(tmp)
                self._enqueue_recovery_event(pair_id, src)
                self.state.remove_in_progress(pair_id, item.src)
                submitted += 1
            else:
                # tmp.size <= src.size → 提交续传任务（带 offset）
                self._enqueue_recovery_event(pair_id, src)
                submitted += 1

        self.state.save_async()
        return submitted

    def _recover_pending_failed(self, pair_id: str) -> int:
        """将 pending_failed 条目重新加入 RetryQueue。

        Args:
            pair_id: 同步对 ID。

        Returns:
            加入 RetryQueue 的条目数。
        """
        pair_state = self.state.get_pair(pair_id)
        if pair_state is None or not pair_state.pending_failed:
            return 0

        count = 0
        retry_queue = getattr(self, "_retry_queue", None)
        if retry_queue is None:
            logger.warning("recover: RetryQueue 未初始化，跳过 pending_failed 恢复")
            return 0

        for item in pair_state.pending_failed:
            retry_queue.add(
                pair_id,
                Path(item.src),
                Path(item.dst),
                "copy",
                PermissionError(item.error),
            )
            count += 1

        # 恢复后清除 state 中的 pending_failed
        self.state.update_pair(pair_id, pending_failed=[])
        self.state.save_async()
        logger.info("recover: pair=%s pending_failed %d 条已加入 RetryQueue", pair_id, count)
        return count

    def _recover_offline_diff(self, pair_id: str) -> None:
        """后台线程执行全量比对，补齐离线期间的差异。

        Args:
            pair_id: 同步对 ID。
        """
        pair = self._pairs.get(pair_id)
        if pair is None:
            return

        logger.info("recover: 开始离线差异扫描 pair=%s", pair_id)
        try:
            scan_a = FolderScanner(pair.folder_a, self._filter).scan()
            if self._stop_flag.is_set():
                return
            scan_b = FolderScanner(pair.folder_b, self._filter).scan()
            if self._stop_flag.is_set():
                return

            diff = Comparator.diff(scan_a, scan_b)
        except OSError as e:
            logger.warning("recover: 离线差异扫描失败 pair=%s: %s", pair_id, e)
            return

        total = len(diff.only_in_a) + len(diff.only_in_b) + len(diff.both_diff)
        logger.info("recover: pair=%s 离线差异数量=%d (A=%d, B=%d, diff=%d)",
                    pair_id, total, len(diff.only_in_a), len(diff.only_in_b), len(diff.both_diff))

        # only_in_a → 复制到 B
        for rel_path in diff.only_in_a:
            if self._stop_flag.is_set():
                return
            self._enqueue_recovery_event(pair_id, pair.folder_a / rel_path, source_side="A")

        # only_in_b → 复制到 A
        for rel_path in diff.only_in_b:
            if self._stop_flag.is_set():
                return
            self._enqueue_recovery_event(pair_id, pair.folder_b / rel_path, source_side="B")

        # both_diff → 时间戳新覆盖旧
        for rel_path, meta_a, meta_b in diff.both_diff:
            if self._stop_flag.is_set():
                return
            if meta_a.mtime >= meta_b.mtime:
                self._enqueue_recovery_event(pair_id, pair.folder_a / rel_path, source_side="A")
            else:
                self._enqueue_recovery_event(pair_id, pair.folder_b / rel_path, source_side="B")

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------

    def _enqueue_recovery_event(
        self, pair_id: str, src: Path, source_side: str | None = None
    ) -> None:
        """将恢复任务构造为 FileEvent 并入队。

        Args:
            pair_id: 同步对 ID。
            src: 源文件路径。
            source_side: "A" 或 "B"，None 时自动推断。
        """
        pair = self._pairs.get(pair_id)
        if pair is None:
            return

        if source_side is None:
            source_id = self._source_id(pair_id, src, pair.folder_a, pair.folder_b)
        else:
            source_id = f"{pair_id}:{source_side}"

        event = FileEvent(
            type="modified",
            src_path=src,
            dest_path=None,
            is_directory=False,
            timestamp=time.time(),
            source_id=source_id,
        )
        self._enqueue_event(pair_id, event)

    @staticmethod
    def _cleanup_tmp(tmp: Path) -> None:
        """安全清理 tmp 文件。"""
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError as e:
            logger.warning("recover: 清理 tmp 失败 %s: %s", tmp, e)

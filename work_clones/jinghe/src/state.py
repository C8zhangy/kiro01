"""Persistent sync state storage."""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

from src.utils.timestamp import filename_stamp

STATE_VERSION: int = 1

logger = logging.getLogger(__name__)


@dataclass
class InProgressItem:
    """进行中的复制任务（用于断点续传）。"""

    src: str
    dst: str
    tmp: str
    size: int
    offset: int
    started: str


@dataclass
class FailedItem:
    """失败任务（用于重试）。"""

    src: str
    dst: str
    error: str
    retry_count: int
    next_retry: str


@dataclass
class PairState:
    """单个同步对的状态。"""

    folder_a: str
    folder_b: str
    initial_sync_done: bool = False
    last_full_scan: str = ""
    sync_mode: str = "auto"
    in_progress: list[InProgressItem] = field(default_factory=list)
    pending_failed: list[FailedItem] = field(default_factory=list)


class SyncState:
    """同步状态持久化管理器。"""

    THROTTLE_SECONDS: float = 10.0

    def __init__(self, path: Path) -> None:
        """初始化状态管理器。"""
        self.path = path
        self._pairs: dict[str, PairState] = {}
        self._lock = threading.RLock()
        self._save_timer: threading.Timer | None = None

    def load(self) -> None:
        """加载状态文件。"""
        with self._lock:
            if not self.path.exists():
                self._pairs = {}
                return

            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._backup_broken_file()
                self._pairs = {}
                return

            version = data.get("version", STATE_VERSION)
            if version != STATE_VERSION:
                logger.warning("未知状态文件版本：%s", version)
            self._pairs = self._pairs_from_dict(data.get("pairs", {}))

    def save(self) -> None:
        """原子写入到磁盘（同步阻塞）。"""
        with self._lock:
            self._cancel_timer_locked()
            payload = self._to_json()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.path.with_name(f"{self.path.name}.tmp")
            with tmp_path.open("w", encoding="utf-8") as file:
                file.write(payload)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp_path, self.path)

    def save_async(self) -> None:
        """节流异步保存。"""
        with self._lock:
            self._cancel_timer_locked()
            timer = threading.Timer(self.THROTTLE_SECONDS, self._run_scheduled_save)
            timer.daemon = True
            self._save_timer = timer
            timer.start()

    def get_pair(self, pair_id: str) -> Optional[PairState]:
        """获取指定同步对的状态，不存在返回 None。"""
        with self._lock:
            pair = self._pairs.get(pair_id)
            return copy.deepcopy(pair) if pair is not None else None

    def get_all_pairs(self) -> dict[str, PairState]:
        """获取所有同步对状态的深拷贝。"""
        with self._lock:
            return copy.deepcopy(self._pairs)

    def update_pair(self, pair_id: str, **fields: Any) -> None:
        """更新或创建同步对。"""
        with self._lock:
            self._validate_pair_fields(fields)
            if pair_id not in self._pairs:
                if "folder_a" not in fields or "folder_b" not in fields:
                    raise ValueError("folder_a and folder_b are required")
                self._pairs[pair_id] = PairState(
                    folder_a=fields.pop("folder_a"),
                    folder_b=fields.pop("folder_b"),
                )
            pair = self._pairs[pair_id]
            for name, value in fields.items():
                setattr(pair, name, value)

    def add_in_progress(self, pair_id: str, item: InProgressItem) -> None:
        """追加一个进行中项。"""
        with self._lock:
            self._require_pair(pair_id).in_progress.append(item)

    def remove_in_progress(self, pair_id: str, src: str) -> None:
        """按 src 移除进行中项；不存在是空操作。"""
        with self._lock:
            pair = self._pairs.get(pair_id)
            if pair is None:
                return
            pair.in_progress = [item for item in pair.in_progress if item.src != src]

    def update_offset(self, pair_id: str, src: str, offset: int) -> None:
        """更新断点续传偏移；pair 或 src 不存在是空操作。"""
        with self._lock:
            pair = self._pairs.get(pair_id)
            if pair is None:
                return
            for item in pair.in_progress:
                if item.src == src:
                    item.offset = offset
                    return

    def _run_scheduled_save(self) -> None:
        with self._lock:
            self._save_timer = None
        try:
            self.save()
        except OSError:
            logger.exception("异步保存状态失败：%r", self.path)

    def _cancel_timer_locked(self) -> None:
        if self._save_timer is not None:
            self._save_timer.cancel()
            self._save_timer = None

    def _to_json(self) -> str:
        data = {
            "version": STATE_VERSION,
            "pairs": {pair_id: asdict(pair) for pair_id, pair in self._pairs.items()},
        }
        return json.dumps(data, ensure_ascii=False, indent=2)

    def _backup_broken_file(self) -> None:
        backup = self.path.with_name(f"{self.path.name}.broken.{filename_stamp()}")
        os.replace(self.path, backup)
        logger.error("状态文件损坏，已备份：%r", backup)

    def _require_pair(self, pair_id: str) -> PairState:
        try:
            return self._pairs[pair_id]
        except KeyError as exc:
            raise KeyError(pair_id) from exc

    def _validate_pair_fields(self, fields: dict[str, Any]) -> None:
        valid_names = set(PairState.__dataclass_fields__)
        unknown = set(fields) - valid_names
        if unknown:
            raise ValueError(f"Unknown pair fields: {sorted(unknown)}")

    def _pairs_from_dict(self, data: dict[str, Any]) -> dict[str, PairState]:
        return {pair_id: self._pair_from_dict(pair) for pair_id, pair in data.items()}

    def _pair_from_dict(self, data: dict[str, Any]) -> PairState:
        # 兼容旧格式：如果有 enabled 字段但无 sync_mode，自动迁移
        sync_mode = data.get("sync_mode", "")
        if not sync_mode:
            enabled = data.get("enabled", True)
            sync_mode = "auto" if enabled else "disabled"
        return PairState(
            folder_a=data["folder_a"],
            folder_b=data["folder_b"],
            initial_sync_done=data.get("initial_sync_done", False),
            last_full_scan=data.get("last_full_scan", ""),
            sync_mode=sync_mode,
            in_progress=[
                InProgressItem(**item) for item in data.get("in_progress", [])
            ],
            pending_failed=[
                FailedItem(**item) for item in data.get("pending_failed", [])
            ],
        )

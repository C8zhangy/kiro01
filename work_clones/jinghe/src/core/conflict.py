"""Conflict resolution helpers for sync decisions."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

from src.core.comparator import FileMetadata

logger = logging.getLogger("sync")


class Resolution(Enum):
    """冲突决议结果。"""

    KEEP_A = "keep_a"
    KEEP_B = "keep_b"
    KEEP_BOTH = "keep_both"
    SKIP = "skip"


@dataclass
class ConflictInfo:
    """单个文件冲突上下文。"""

    rel_path: str
    file_a: Path
    file_b: Path
    meta_a: FileMetadata
    meta_b: FileMetadata
    reason: str


class ConflictResolver:
    """冲突决议器。"""

    VALID_STRATEGIES = ("timestamp", "ask")
    TIMESTAMP_TOLERANCE = 2.0

    def __init__(
        self,
        strategy: str = "timestamp",
        ask_callback: Optional[Callable[[ConflictInfo], Resolution]] = None,
    ) -> None:
        """初始化冲突决议器。"""
        self._validate_strategy(strategy)
        self.strategy = strategy
        self.ask_callback = ask_callback

    def resolve(self, conflict: ConflictInfo) -> Resolution:
        """根据策略给出决议。"""
        if conflict.reason == "type_conflict" or self.strategy == "ask":
            resolution = self._ask_or_skip(conflict)
        else:
            resolution = self._resolve_by_timestamp(conflict)

        logger.info(
            "冲突决议：%s | A mtime=%s | B mtime=%s | resolution=%s",
            conflict.rel_path,
            conflict.meta_a.mtime,
            conflict.meta_b.mtime,
            resolution.value,
        )
        return resolution

    def set_strategy(self, strategy: str) -> None:
        """切换策略，立即生效。"""
        self._validate_strategy(strategy)
        self.strategy = strategy

    def _resolve_by_timestamp(self, conflict: ConflictInfo) -> Resolution:
        delta = conflict.meta_a.mtime - conflict.meta_b.mtime
        if delta > self.TIMESTAMP_TOLERANCE:
            return Resolution.KEEP_A
        if delta < -self.TIMESTAMP_TOLERANCE:
            return Resolution.KEEP_B
        return self._ask_or_skip(conflict)

    def _ask_or_skip(self, conflict: ConflictInfo) -> Resolution:
        if self.ask_callback is None:
            return Resolution.SKIP
        return self.ask_callback(conflict)

    def _validate_strategy(self, strategy: str) -> None:
        if strategy not in self.VALID_STRATEGIES:
            raise ValueError(f"Invalid conflict resolution strategy: {strategy}")

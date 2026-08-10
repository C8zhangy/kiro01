"""任务状态机：管理一批文件的状态流转。"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)

# 合法的状态转换表
_ALLOWED: dict[str, set[str]] = {
    "pending":   {"running", "cancelled"},
    "running":   {"done", "failed", "cancelled"},
    "done":      set(),
    "failed":    set(),
    "cancelled": set(),
}


class TaskState(Enum):
    """文件任务状态枚举。"""

    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class InvalidTransitionError(Exception):
    """非法状态转换。"""


@dataclass
class FileTask:
    """单文件任务状态。"""

    file_path: str
    state: TaskState = TaskState.PENDING
    error_msg: Optional[str] = None
    progress_pct: int = 0


class StateMachine:
    """管理一批文件的状态流转。"""

    def __init__(self, file_paths: list[str]) -> None:
        """初始化，所有文件初始状态为 PENDING。

        Args:
            file_paths: 待处理文件路径列表。
        """
        self._tasks: dict[str, FileTask] = {
            p: FileTask(file_path=p) for p in file_paths
        }

    def transition(
        self,
        file_path: str,
        new_state: TaskState,
        error_msg: Optional[str] = None,
    ) -> None:
        """状态流转，非法转换抛 InvalidTransitionError。

        Args:
            file_path: 文件路径。
            new_state: 目标状态。
            error_msg: 可选错误信息（FAILED 时使用）。

        Raises:
            KeyError: 文件路径不存在。
            InvalidTransitionError: 非法状态转换。
        """
        task = self._tasks[file_path]
        current = task.state.value
        target = new_state.value
        if target not in _ALLOWED[current]:
            raise InvalidTransitionError(
                f"{file_path}: {current} → {target} 不允许"
            )
        task.state = new_state
        if error_msg is not None:
            task.error_msg = error_msg
        logger.debug("状态转换 %s: %s → %s", file_path, current, target)

    def get_task(self, file_path: str) -> FileTask:
        """获取单文件任务状态。

        Args:
            file_path: 文件路径。

        Returns:
            FileTask 对象。
        """
        return self._tasks[file_path]

    def get_all(self) -> list[FileTask]:
        """获取所有文件任务状态列表。

        Returns:
            FileTask 列表，顺序与初始化时一致。
        """
        return list(self._tasks.values())

    def update_progress(self, file_path: str, pct: int) -> None:
        """更新文件处理进度百分比。

        Args:
            file_path: 文件路径。
            pct: 进度百分比 0-100。
        """
        self._tasks[file_path].progress_pct = pct

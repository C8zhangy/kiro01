"""进度事件总线：Worker子进程 → UI主线程。"""
from __future__ import annotations

import logging
import queue
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Union

logger = logging.getLogger(__name__)

_QUEUE_MAXSIZE = 200

# 支持 queue.Queue 和 multiprocessing.Queue 的联合类型
_QueueType = Union["queue.Queue[ProgressEvent]", "multiprocessing.Queue[ProgressEvent]"]


class EventType(Enum):
    """进度事件类型。"""

    FILE_START = "file_start"
    PROGRESS = "progress"
    FILE_DONE = "file_done"
    FILE_FAILED = "file_failed"
    BATCH_DONE = "batch_done"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class ProgressEvent:
    """进度事件。"""

    event_type: EventType
    file_path: str
    progress_pct: int = 0
    message: str = ""
    error: Optional[str] = None


class ProgressBus:
    """线程/进程安全的事件总线，UI侧通过 poll 消费。

    默认使用 multiprocessing.Queue 支持跨进程通信。
    可通过 _queue 参数注入自定义队列（测试用）。
    """

    def __init__(self, _queue: Optional[_QueueType] = None) -> None:
        """初始化事件队列。

        Args:
            _queue: 可选的外部队列（测试注入用）。默认创建 multiprocessing.Queue。
        """
        if _queue is not None:
            self._q: _QueueType = _queue
        else:
            import multiprocessing
            self._q = multiprocessing.Queue(maxsize=_QUEUE_MAXSIZE)

    def emit(self, event: ProgressEvent) -> None:
        """Worker侧发送事件（放入队列），队列满时丢弃并记录警告。

        Args:
            event: 要发送的进度事件。
        """
        try:
            self._q.put_nowait(event)
        except queue.Full:
            logger.warning("ProgressBus 队列已满，丢弃事件: %s %s", event.event_type, event.file_path)

    def poll(self, max_events: int = 20) -> list[ProgressEvent]:
        """UI侧非阻塞批量取事件。

        Args:
            max_events: 单次最多取出的事件数量。

        Returns:
            事件列表，可能为空。
        """
        events: list[ProgressEvent] = []
        for _ in range(max_events):
            try:
                events.append(self._q.get_nowait())
            except queue.Empty:
                break
        return events

    def clear(self) -> None:
        """清空队列（取消时调用）。"""
        while True:
            try:
                self._q.get_nowait()
            except queue.Empty:
                break

"""Watchdog-based folder watcher."""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

try:
    from watchdog.events import FileSystemEvent, FileSystemEventHandler, FileSystemMovedEvent
    from watchdog.observers import Observer
except ModuleNotFoundError:
    venv_site = Path(__file__).resolve().parents[2] / ".venv" / "Lib" / "site-packages"
    if venv_site.exists():
        sys.path.insert(0, str(venv_site))
        from watchdog.events import FileSystemEvent, FileSystemEventHandler, FileSystemMovedEvent
        from watchdog.observers import Observer
    else:
        raise

from src.core.filter import ExcludeFilter

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class FileEvent:
    """统一文件事件。"""

    type: str
    src_path: Path
    dest_path: Optional[Path]
    is_directory: bool
    timestamp: float
    source_id: str


class DebounceFilter:
    """合并时间窗口内同一文件的多次事件，窗口结束后批量 flush。

    Args:
        window_seconds: 去抖窗口秒数（默认 1.0）。
        flush_callback: 窗口结束时调用，参数为合并后的事件列表。
    """

    def __init__(
        self,
        window_seconds: float = 1.0,
        flush_callback: Callable[[List[FileEvent]], None] | None = None,
    ) -> None:
        self._window = window_seconds
        self._callback = flush_callback
        # key: src_path → 最新事件
        self._pending: dict[Path, FileEvent] = {}
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()

    def feed(self, event: FileEvent) -> None:
        """接收事件。同一 src_path 保留最新；删除事件不合并（直接 flush）。

        Args:
            event: 文件系统事件。
        """
        # 删除事件不合并，立即单独 flush
        if event.type == "deleted":
            self._flush_single(event)
            return

        with self._lock:
            self._pending[event.src_path] = event
            # 取消旧 timer，重置窗口
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(self._window, self._on_timer)
            self._timer.daemon = True
            self._timer.start()

    def flush(self) -> None:
        """立即 flush 所有待处理事件（程序退出时调用）。"""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            events = list(self._pending.values())
            self._pending.clear()

        if events and self._callback is not None:
            self._callback(events)

    def cancel(self) -> None:
        """取消待定 timer，不 flush（stop 时调用）。"""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self._pending.clear()

    def _on_timer(self) -> None:
        """Timer 到期回调，flush 所有 pending 事件。"""
        with self._lock:
            self._timer = None
            events = list(self._pending.values())
            self._pending.clear()

        if events and self._callback is not None:
            self._callback(events)

    def _flush_single(self, event: FileEvent) -> None:
        """立即 flush 单个事件（不经过 pending 合并）。"""
        if self._callback is not None:
            self._callback([event])


class EventBurstDetector:
    """检测短时间内同一目录下的事件爆发。

    Args:
        threshold: 触发爆发的事件数阈值（默认 100）。
        window: 检测窗口秒数（默认 1.0）。
    """

    def __init__(self, threshold: int = 100, window: float = 1.0) -> None:
        self._threshold = threshold
        self._window = window
        # key: dir_path → deque of timestamps
        self._buckets: dict[Path, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def feed(self, event: FileEvent) -> bool:
        """接收事件，返回 True 表示该目录已进入爆发模式。

        Args:
            event: 文件系统事件。

        Returns:
            True 表示爆发，调用方应改为目录级扫描。
        """
        dir_path = event.src_path.parent
        now = time.time()
        cutoff = now - self._window

        with self._lock:
            bucket = self._buckets[dir_path]
            # 移除窗口外的旧事件
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            bucket.append(now)
            return len(bucket) >= self._threshold

    def reset(self, dir_path: Path) -> None:
        """重置指定目录的计数器。

        Args:
            dir_path: 目录路径。
        """
        with self._lock:
            self._buckets.pop(dir_path, None)


class FolderWatcher:
    """目录递归监控器，封装 watchdog。"""

    JOIN_TIMEOUT: float = 5.0

    def __init__(
        self,
        root: Path,
        source_id: str,
        callback: Callable[[FileEvent], None],
        exclude_filter: ExcludeFilter,
        debounce_seconds: float = 0.0,
    ) -> None:
        """初始化目录监控器。

        Args:
            root: 监控根目录。
            source_id: 事件来源标识。
            callback: 事件回调函数。
            exclude_filter: 排除过滤器。
            debounce_seconds: 去抖窗口秒数，0 表示关闭去抖。
        """
        self.root = root
        self.source_id = source_id
        self.callback = callback
        self.exclude_filter = exclude_filter
        self._paused = threading.Event()
        self._observer: Observer | None = None

        # 仅在 debounce_seconds > 0 时创建 DebounceFilter
        if debounce_seconds > 0:
            self._debounce: DebounceFilter | None = DebounceFilter(
                window_seconds=debounce_seconds,
                flush_callback=self._flush_batch,
            )
        else:
            self._debounce = None

    def _flush_batch(self, events: List[FileEvent]) -> None:
        """DebounceFilter 批量 flush 回调，逐个触发 callback。"""
        for event in events:
            self.callback(event)

    def start(self) -> None:
        """启动监控（recursive=True）。"""
        if self._observer is not None:
            raise RuntimeError("FolderWatcher has already started")

        observer = Observer()
        handler = _FolderEventHandler(self)
        observer.schedule(handler, str(self.root), recursive=True)
        observer.start()
        self._observer = observer

    def stop(self) -> None:
        """停止监控并 join observer 线程。"""
        observer = self._observer
        if observer is None:
            return

        # 先 flush 待处理事件，不丢失
        if self._debounce is not None:
            self._debounce.flush()

        observer.stop()
        observer.join(self.JOIN_TIMEOUT)
        if observer.is_alive():
            logger.warning("watchdog observer stop timeout: %r", self.root)
        self._observer = None

    def pause(self) -> None:
        """暂停事件分发。"""
        self._paused.set()

    def resume(self) -> None:
        """恢复事件分发。"""
        self._paused.clear()

    def is_paused(self) -> bool:
        """当前是否处于暂停状态。"""
        return self._paused.is_set()

    def _dispatch(
        self,
        event_type: str,
        src_path: Path,
        dest_path: Path | None,
        is_directory: bool,
    ) -> None:
        if self._paused.is_set() or self._is_excluded(src_path, dest_path):
            return

        event = FileEvent(
            type=event_type,
            src_path=src_path,
            dest_path=dest_path,
            is_directory=is_directory,
            timestamp=time.time(),
            source_id=self.source_id,
        )

        if self._debounce is not None:
            self._debounce.feed(event)
        else:
            self.callback(event)

    def _is_excluded(self, src_path: Path, dest_path: Path | None) -> bool:
        if self.exclude_filter.is_excluded(src_path, self.root):
            return True
        return dest_path is not None and self.exclude_filter.is_excluded(dest_path, self.root)


class _FolderEventHandler(FileSystemEventHandler):
    def __init__(self, watcher: FolderWatcher) -> None:
        super().__init__()
        self.watcher = watcher

    def on_created(self, event: FileSystemEvent) -> None:
        self.watcher._dispatch("created", Path(event.src_path), None, event.is_directory)

    def on_modified(self, event: FileSystemEvent) -> None:
        self.watcher._dispatch("modified", Path(event.src_path), None, event.is_directory)

    def on_deleted(self, event: FileSystemEvent) -> None:
        self.watcher._dispatch("deleted", Path(event.src_path), None, event.is_directory)

    def on_moved(self, event: FileSystemMovedEvent) -> None:
        self.watcher._dispatch(
            "moved",
            Path(event.src_path),
            Path(event.dest_path),
            event.is_directory,
        )

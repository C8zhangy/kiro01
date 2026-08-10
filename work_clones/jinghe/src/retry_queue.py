"""文件锁定重试队列：被占用文件定时重试，超时放弃。"""

from __future__ import annotations

import copy
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from src.logger import get_app_logger

_logger = get_app_logger(__name__)


@dataclass
class RetryItem:
    """单个重试条目。"""

    pair_id: str
    src: Path
    dst: Path
    operation: str  # "copy" | "delete" | "rename"
    retry_count: int = 0
    next_retry: float = field(default_factory=time.time)
    last_error: str = ""


class RetryQueue:
    """文件锁定重试队列。

    被占用（PermissionError）的文件加入此队列，每隔 interval_seconds 秒
    尝试一次，超过 max_retries 次后记 WARNING 日志并放弃。

    Args:
        on_retry_success: 重试成功时的回调 (pair_id, src, dst, operation)。
        max_retries: 最大重试次数，默认 30（约 5 分钟）。
        interval_seconds: 重试间隔秒数，默认 10。
    """

    def __init__(
        self,
        on_retry_success: Optional[Callable[[str, Path, Path, str], None]] = None,
        max_retries: int = 30,
        interval_seconds: int = 10,
    ) -> None:
        self._on_retry_success = on_retry_success
        self._max_retries = max_retries
        self._interval = interval_seconds
        self._items: dict[str, RetryItem] = {}  # key = src.as_posix()
        self._lock = threading.Lock()
        self._stop_flag = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------

    def start(self) -> None:
        """启动重试线程。重复调用是空操作。"""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_flag.clear()
        self._thread = threading.Thread(
            target=self._retry_loop,
            name="retry-queue",
            daemon=True,
        )
        self._thread.start()
        _logger.info("RetryQueue 已启动（max_retries=%d, interval=%ds）",
                     self._max_retries, self._interval)

    def stop(self) -> None:
        """停止重试线程并等待退出。重复调用是空操作。"""
        self._stop_flag.set()
        if self._thread is not None:
            self._thread.join(timeout=self._interval + 2)
            self._thread = None
        _logger.info("RetryQueue 已停止")

    # ------------------------------------------------------------------
    # 队列操作
    # ------------------------------------------------------------------

    def add(
        self,
        pair_id: str,
        src: Path,
        dst: Path,
        operation: str,
        error: Exception,
    ) -> None:
        """添加重试条目。同一 src 已在队列时合并（更新 operation/dst）。

        Args:
            pair_id: 同步对 ID。
            src: 源文件路径。
            dst: 目标文件路径。
            operation: 操作类型（"copy" | "delete" | "rename"）。
            error: 触发重试的原始异常。
        """
        key = src.as_posix()
        with self._lock:
            if key in self._items:
                # 合并：更新 dst/operation/last_error，保留 retry_count
                item = self._items[key]
                item.dst = dst
                item.operation = operation
                item.last_error = str(error)
                _logger.debug("RetryQueue 合并条目：%s", src)
            else:
                self._items[key] = RetryItem(
                    pair_id=pair_id,
                    src=src,
                    dst=dst,
                    operation=operation,
                    next_retry=time.time() + self._interval,
                    last_error=str(error),
                )
                _logger.info("RetryQueue 新增条目：%s（操作=%s）", src, operation)

    def remove(self, src: Path) -> None:
        """从队列移除指定条目。不存在时静默忽略。"""
        key = src.as_posix()
        with self._lock:
            self._items.pop(key, None)

    def get_pending(self) -> list[RetryItem]:
        """返回当前队列快照（深拷贝）。"""
        with self._lock:
            return copy.deepcopy(list(self._items.values()))

    def __len__(self) -> int:
        """队列当前条目数。"""
        with self._lock:
            return len(self._items)

    # ------------------------------------------------------------------
    # 内部实现
    # ------------------------------------------------------------------

    def _retry_loop(self) -> None:
        """重试主循环：每秒检查一次 ready 条目。"""
        while not self._stop_flag.is_set():
            try:
                self._process_ready()
            except Exception:
                _logger.exception("RetryQueue 循环异常")
            self._stop_flag.wait(timeout=1)

    def _process_ready(self) -> None:
        """处理所有到期的重试条目。"""
        now = time.time()
        with self._lock:
            ready = [
                item for item in self._items.values()
                if item.next_retry <= now
            ]

        for item in ready:
            self._try_one(item, now)

    def _try_one(self, item: RetryItem, now: float) -> None:
        """尝试重试单个条目。"""
        try:
            # 用独占模式打开源文件，能打开说明锁已释放
            with open(item.src, "rb"):
                pass
        except (PermissionError, OSError) as e:
            # 仍被占用
            with self._lock:
                if item.src.as_posix() not in self._items:
                    return  # 已被外部 remove
                item.retry_count += 1
                item.last_error = str(e)
                if item.retry_count >= self._max_retries:
                    _logger.warning(
                        "文件持续被占用，放弃同步：%s（重试 %d 次，最后错误：%s）",
                        item.src, item.retry_count, e,
                    )
                    self._items.pop(item.src.as_posix(), None)
                else:
                    item.next_retry = now + self._interval
                    _logger.debug(
                        "RetryQueue 重试失败（%d/%d）：%s",
                        item.retry_count, self._max_retries, item.src,
                    )
            return

        # 文件可读，触发回调
        _logger.info("RetryQueue 重试成功：%s（操作=%s）", item.src, item.operation)
        with self._lock:
            self._items.pop(item.src.as_posix(), None)

        if self._on_retry_success is not None:
            try:
                self._on_retry_success(item.pair_id, item.src, item.dst, item.operation)
            except Exception:
                _logger.exception("RetryQueue on_retry_success 回调异常：%s", item.src)

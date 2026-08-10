"""防止双向同步回环的路径标记守卫。"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import logging

logger = logging.getLogger(__name__)


class LoopGuard:
    """记录同步产生的写操作路径，过滤回声事件。

    同步前 mark(target_path)，watcher 收到事件时 is_loop(path) 判断是否为回声。
    TTL 过期后标记自动失效，允许用户修改该文件时正常同步。

    Args:
        ttl_seconds: 标记有效期秒数（默认 5.0）。
    """

    def __init__(self, ttl_seconds: float = 5.0) -> None:
        self._ttl = ttl_seconds
        # key: 标准化路径字符串, value: mark 时间戳
        self._marks: dict[str, float] = {}
        self._lock = threading.Lock()

    def mark(self, path: Path) -> None:
        """同步前标记目标路径。

        Args:
            path: 即将被同步写入的目标文件路径。
        """
        key = self._normalize(path)
        if key is None:
            return
        with self._lock:
            self._marks[key] = time.time()

    def is_loop(self, path: Path) -> bool:
        """判断事件是否为同步回声。

        Args:
            path: watcher 报告的事件路径。

        Returns:
            True 表示是回声，应丢弃。
        """
        key = self._normalize(path)
        if key is None:
            return False
        with self._lock:
            mark_time = self._marks.get(key)
            if mark_time is None:
                return False
            if time.time() - mark_time <= self._ttl:
                return True
            # 顺手清除已过期条目
            del self._marks[key]
            return False

    def clear_expired(self) -> None:
        """清除所有已过期的标记（防止内存膨胀）。"""
        now = time.time()
        with self._lock:
            expired = [k for k, t in self._marks.items() if now - t > self._ttl]
            for k in expired:
                del self._marks[k]

    def __len__(self) -> int:
        """当前有效标记数。"""
        with self._lock:
            return len(self._marks)

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------

    def _normalize(self, path: Path) -> str | None:
        """标准化路径：resolve + normcase，失败时返回 None。

        Args:
            path: 原始路径。

        Returns:
            标准化字符串，或 None（resolve 失败时）。
        """
        try:
            return os.path.normcase(str(path.resolve()))
        except OSError:
            # 设备拔出等情况下 resolve() 可能抛 OSError，降级处理
            logger.debug("LoopGuard: resolve 失败，降级使用原始路径 %r", path)
            try:
                return os.path.normcase(str(path))
            except Exception:
                return None

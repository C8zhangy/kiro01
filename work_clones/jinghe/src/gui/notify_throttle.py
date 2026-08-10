"""通知节流器：相同消息在窗口期内只发一次。"""

from __future__ import annotations

import threading
import time


class NotifyThrottle:
    """基于 key 的时间窗口节流器。

    Args:
        window_seconds: 同一 key 的最小间隔秒数。
    """

    def __init__(self, window_seconds: int = 60) -> None:
        """初始化节流窗口。"""
        self._window = window_seconds
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def should_send(self, key: str) -> bool:
        """判断 key 是否可以发送。

        Args:
            key: 节流标识（通常是 title+message 的组合）。

        Returns:
            True 可发送，False 被节流。
        """
        now = time.time()
        with self._lock:
            last = self._last.get(key)
            if last is not None and now - last < self._window:
                return False
            self._last[key] = now
            return True

    def reset(self, key: str | None = None) -> None:
        """重置节流状态。

        Args:
            key: 指定 key 重置；None 则全部重置。
        """
        with self._lock:
            if key is None:
                self._last.clear()
            else:
                self._last.pop(key, None)

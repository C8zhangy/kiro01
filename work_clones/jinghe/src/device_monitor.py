"""移动设备可访问性监控器。"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from pathlib import Path
from typing import TYPE_CHECKING

from src.logger import get_app_logger

if TYPE_CHECKING:
    from src.gui.tray import TrayIcon
    from src.manager import SyncManager, SyncPair

APP_NAME: str = "镜合"
DEBOUNCE_COUNT: int = 2
ACCESS_CHECK_TIMEOUT: float = 1.0


class DeviceMonitor:
    """后台轮询同步路径可访问性，断开时暂停、重连时恢复。

    Args:
        manager: SyncManager 实例。
        tray: TrayIcon 实例（用于 notify）。
        interval: 轮询间隔秒数。
    """

    def __init__(
        self,
        manager: "SyncManager",
        tray: "TrayIcon",
        interval: int = 5,
    ) -> None:
        """初始化设备监控器。"""
        self._manager = manager
        self._tray = tray
        self._interval = interval
        self._stop_flag = threading.Event()
        self._thread: threading.Thread | None = None
        self._states: dict[str, dict[str, bool]] = {}
        self._debounce: dict[str, dict[str, int]] = {}
        self._disconnected: set[str] = set()
        self._lock = threading.RLock()
        self._log = get_app_logger(__name__)

    def start(self) -> None:
        """启动监控线程。重复调用是空操作。

        Raises:
            RuntimeError: manager 未启动时。
        """
        with self._lock:
            thread = self._thread
            if thread is not None and thread.is_alive():
                return
            if not self._manager.is_running():
                raise RuntimeError("SyncManager must be started before DeviceMonitor")
            self._stop_flag.clear()
            self._thread = threading.Thread(
                target=self._check_loop,
                name="device-monitor",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        """停止监控线程并等待退出。重复调用是空操作。"""
        with self._lock:
            thread = self._thread
            if thread is None:
                return
            self._stop_flag.set()

        thread.join(timeout=self._interval + 2)

        with self._lock:
            if self._thread is thread:
                self._thread = None

    def is_running(self) -> bool:
        """监控线程是否在运行。

        Returns:
            True 表示运行中。
        """
        with self._lock:
            thread = self._thread
            return thread is not None and thread.is_alive() and not self._stop_flag.is_set()

    def get_disconnected_pairs(self) -> set[str]:
        """返回当前处于断开状态的 pair_id 集合。

        Returns:
            断开中的 pair_id 集合。
        """
        with self._lock:
            return set(self._disconnected)

    def _check_loop(self) -> None:
        while not self._stop_flag.is_set():
            try:
                self._check_all_pairs()
            except Exception:
                self._log.exception("设备监控循环异常")
            self._stop_flag.wait(timeout=self._interval)

    def _check_all_pairs(self) -> None:
        pairs = self._manager.get_pairs()
        pair_ids: set[str] = set()
        for pair in pairs:
            pair_ids.add(pair.id)
            self._check_pair(pair)
        self._prune_removed_pairs(pair_ids)

    def _check_pair(self, pair: "SyncPair") -> None:
        statuses = {
            "a": self._is_accessible(pair.folder_a),
            "b": self._is_accessible(pair.folder_b),
        }
        for side, accessible in statuses.items():
            if self._update_debounce(pair.id, side, accessible):
                self._set_state(pair.id, side, accessible)
        self._apply_pair_state(pair)

    def _is_accessible(self, path: Path) -> bool:
        """带超时的路径可访问性检查。"""

        def check_access() -> bool:
            try:
                return path.exists() and os.access(str(path), os.R_OK | os.W_OK)
            except OSError:
                return False

        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(check_access)
        try:
            return future.result(timeout=ACCESS_CHECK_TIMEOUT)
        except FuturesTimeout:
            self._log.warning("路径访问检查超时：%s", path)
            return False
        except Exception:
            self._log.exception("路径访问检查异常：%s", path)
            return False
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _update_debounce(self, pair_id: str, side: str, accessible: bool) -> bool:
        with self._lock:
            old_state = self._states.get(pair_id, {}).get(side, True)
            if accessible == old_state:
                self._debounce.get(pair_id, {}).pop(side, None)
                return False

            side_counts = self._debounce.setdefault(pair_id, {})
            count = side_counts.get(side, 0) + 1
            if count >= DEBOUNCE_COUNT:
                side_counts.pop(side, None)
                return True
            side_counts[side] = count
            return False

    def _set_state(self, pair_id: str, side: str, accessible: bool) -> None:
        with self._lock:
            pair_state = self._states.setdefault(pair_id, {"a": True, "b": True})
            pair_state[side] = accessible

    def _apply_pair_state(self, pair: "SyncPair") -> None:
        with self._lock:
            state = self._states.setdefault(pair.id, {"a": True, "b": True})
            is_connected = state["a"] and state["b"]
            if not is_connected and pair.id not in self._disconnected:
                self._disconnected.add(pair.id)
                action = "disconnect"
            elif is_connected and pair.id in self._disconnected:
                self._disconnected.remove(pair.id)
                action = "reconnect"
            else:
                return

        if action == "disconnect":
            self._handle_disconnect(pair)
        else:
            self._handle_reconnect(pair)

    def _handle_disconnect(self, pair: "SyncPair") -> None:
        self._manager.pause_pair(pair.id)
        self._tray.notify(
            f"{APP_NAME}：设备已断开",
            self._format_pair_paths(pair),
            icon_type="warning",
            timeout_seconds=5,
        )

    def _handle_reconnect(self, pair: "SyncPair") -> None:
        self._manager.restart_watcher(pair.id)
        self._manager.trigger_manual_sync(pair.id)
        self._manager.resume_pair(pair.id)
        self._tray.notify(
            f"{APP_NAME}：设备已重新连接",
            self._format_pair_paths(pair),
            icon_type="info",
            timeout_seconds=5,
        )

    def _format_pair_paths(self, pair: "SyncPair") -> str:
        return f"{pair.folder_a}\n{pair.folder_b}"

    def _prune_removed_pairs(self, pair_ids: set[str]) -> None:
        with self._lock:
            stale_ids = set(self._states) - pair_ids
            for pair_id in stale_ids:
                self._states.pop(pair_id, None)
                self._debounce.pop(pair_id, None)
                self._disconnected.discard(pair_id)

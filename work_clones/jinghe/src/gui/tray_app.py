"""Tray application integration layer."""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from src.config import Config
from src.gui.float_window import FloatWindow, StatsSnapshot
from src.gui.tray import TrayIcon
from src.gui.tray_app_menu import TrayAppMenuMixin
from src.logger import get_app_logger
from src.manager import SyncManager
from src.utils.paths import get_resource_path
from src.utils.timestamp import parse_str

STATE_IDLE: str = "idle"
STATE_SYNCING: str = "syncing"
STATE_PAUSED: str = "paused"
STATE_ERROR: str = "error"

POLL_INTERVAL: float = 0.5
SYNC_ACTIVE_WINDOW: float = 3.0

ICON_FILES: dict[str, str] = {
    STATE_IDLE: "idle.ico",
    STATE_SYNCING: "syncing.ico",
    STATE_PAUSED: "paused.ico",
    STATE_ERROR: "error.ico",
}


class TrayApp(TrayAppMenuMixin):
    """托盘应用整合层：TrayIcon + 状态轮询 + 默认菜单 + 双击占位。"""

    def __init__(
        self,
        manager: SyncManager,
        config: Config,
        icon_dir: Path,
        on_double_click: Optional[Callable[[], None]] = None,
    ) -> None:
        """初始化托盘整合层。

        Args:
            manager: 已 start 的 SyncManager 实例。
            config: 已 load 的 Config 实例。
            icon_dir: 状态 ICO 所在目录。
            on_double_click: 双击回调，None 时仅记录占位日志。

        Raises:
            FileNotFoundError: idle.ico 缺失。
        """
        self.manager = manager
        self.config = config
        self.icon_dir = Path(icon_dir)
        self._log = get_app_logger(__name__)
        self._missing_icons = self._find_missing_icons()
        self._user_on_double_click = on_double_click
        self._init_menu_state()
        self._last_seen_failed = 0
        self._float_window: FloatWindow | None = self._try_build_float_window()
        self.icon = TrayIcon(
            self._icon_path_for(STATE_IDLE),
            tooltip=self._tooltip_for(STATE_IDLE),
            on_left_click=self._on_left_click,
            on_double_click=self._on_double_click,
        )
        self._menu = self._build_default_menu()
        self._stop_flag = threading.Event()
        self._poll_thread: threading.Thread | None = None
        self._started = False
        self._stopped = False

    def run(self) -> None:
        """启动托盘和状态轮询，阻塞直到 stop()。

        Raises:
            RuntimeError: 重复调用 run()。
        """
        if self._started:
            raise RuntimeError("TrayApp has already started")
        self._started = True
        self._stopped = False
        self._stop_flag.clear()
        self.icon.show()
        self.icon.set_menu(self._menu)
        self._start_poll_thread()
        try:
            self.icon.run()
        finally:
            self.stop()

    def stop(self) -> None:
        """请求停止托盘应用，可重复调用。

        Returns:
            None。
        """
        if self._stopped:
            return
        self._stopped = True
        self._stop_flag.set()
        if self._float_window is not None:
            self._float_window.close()
        self.icon.stop()
        self.icon.hide()
        self._join_poll_thread()
        # 停止 TkHost（弹窗宿主线程）
        from src.gui.dialogs import _get_shared_tk_host, _shutdown_shared_tk_host
        _shutdown_shared_tk_host()

    def get_current_state(self) -> str:
        """供外部查询当前状态。

        Returns:
            4 个状态常量之一。
        """
        return self._compute_state()

    def _compute_state(self) -> str:
        """从 manager 推导当前状态。"""
        if self._sync_paused:
            return STATE_PAUSED
        if not self.manager.is_running():
            return STATE_PAUSED
        stats = self.manager.get_stats()
        if stats.failed > self._last_seen_failed:
            self._last_seen_failed = stats.failed
            return STATE_ERROR
        if self._is_recently_active(stats.last_sync):
            return STATE_SYNCING
        return STATE_IDLE

    def _icon_path_for(self, state: str) -> Path:
        """返回状态对应 ICO 路径，缺失时 fallback 到 idle.ico。"""
        if state in self._missing_icons or state not in ICON_FILES:
            return self.icon_dir / ICON_FILES[STATE_IDLE]
        return self.icon_dir / ICON_FILES[state]

    def _tooltip_for(self, state: str) -> str:
        """返回状态对应 tooltip 文本。"""
        stats = self.manager.get_stats()
        if state == STATE_SYNCING:
            return f"镜合 — 正在同步（成功 {stats.success} / 失败 {stats.failed}）"
        if state == STATE_PAUSED:
            return "镜合 — 已暂停"
        if state == STATE_ERROR:
            return f"镜合 — 有错误（失败 {stats.failed}），点击查看"
        return "镜合 — 运行中"

    def _find_missing_icons(self) -> set[str]:
        idle_path = self.icon_dir / ICON_FILES[STATE_IDLE]
        if not idle_path.exists():
            raise FileNotFoundError(f"idle.ico 必须存在于 {self.icon_dir}")
        missing = set()
        for state, filename in ICON_FILES.items():
            if state == STATE_IDLE:
                continue
            if not (self.icon_dir / filename).exists():
                self._log.warning("缺少状态图标 %s，将 fallback 到 idle.ico", filename)
                missing.add(state)
        return missing

    def _start_poll_thread(self) -> None:
        self._last_seen_failed = self.manager.get_stats().failed
        self._poll_thread = threading.Thread(
            target=self._status_poll_loop,
            name="tray-status-poller",
            daemon=True,
        )
        self._poll_thread.start()

    def _status_poll_loop(self) -> None:
        last_state: str | None = None
        while not self._stop_flag.is_set():
            try:
                last_state = self._poll_once(last_state)
            except Exception:
                self._log.exception("状态轮询循环异常")
            if self._stop_flag.wait(POLL_INTERVAL):
                break

    def _poll_once(self, last_state: str | None) -> str:
        state = self._compute_state()
        if state != last_state:
            self._apply_state(state)
            return state
        return last_state if last_state is not None else state

    def _apply_state(self, state: str) -> None:
        self.icon.set_icon(self._icon_path_for(state))
        self.icon.set_tooltip(self._tooltip_for(state))
        self._refresh_menu_status(state)

    def _is_recently_active(self, last_sync: str) -> bool:
        if not last_sync:
            return False
        try:
            last_dt = parse_str(last_sync)
        except ValueError:
            self._log.warning("last_sync 格式异常: %s", last_sync)
            return False
        elapsed = (datetime.now() - last_dt).total_seconds()
        return 0 <= elapsed < SYNC_ACTIVE_WINDOW

    def _on_exit(self) -> None:
        self._log.info("用户从菜单退出")
        self.icon.stop()

    def _on_double_click(self) -> None:
        if self._user_on_double_click is not None:
            self.icon._safe_call(self._user_on_double_click)
        else:
            self._log.info("双击触发（占位）")

    def _on_left_click(self) -> None:
        """单击托盘图标：切换悬浮窗显示/隐藏。"""
        if self._float_window is None:
            self._log.info("单击触发（悬浮窗不可用）")
            return
        if self._float_window.is_alive():
            self._float_window.close()
        else:
            self._float_window = self._try_build_float_window()
            if self._float_window is not None:
                self._float_window.run_threaded()

    def _try_build_float_window(self) -> FloatWindow | None:
        """尝试构建悬浮窗，失败时降级返回 None。"""
        try:
            anim_dir = get_resource_path("assets/anim")
            return FloatWindow(
                anim_dir=anim_dir,
                state_provider=self.get_current_state,
                stats_provider=self._make_stats_snapshot,
            )
        except Exception:
            self._log.exception("悬浮窗初始化失败，单击功能不可用")
            return None

    def _make_stats_snapshot(self) -> StatsSnapshot:
        """生成统计快照供悬浮窗使用。"""
        stats = self.manager.get_stats()
        return StatsSnapshot(
            today_count=stats.success,
            last_sync=stats.last_sync,
        )

    def _join_poll_thread(self) -> None:
        thread = self._poll_thread
        if thread is None or thread is threading.current_thread():
            return
        if thread.is_alive():
            thread.join(timeout=2.0)

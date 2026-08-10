"""Floating status window with simple frame animation."""

from __future__ import annotations

import threading
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image, ImageTk

from src.logger import get_app_logger

STATE_IDLE: str = "idle"
STATE_SYNCING: str = "syncing"
STATE_PAUSED: str = "paused"
STATE_ERROR: str = "error"
STATES: tuple[str, ...] = (STATE_IDLE, STATE_SYNCING, STATE_PAUSED, STATE_ERROR)

WINDOW_W: int = 220
WINDOW_H: int = 220
MARGIN_RIGHT: int = 20
MARGIN_BOTTOM: int = 60
ANIM_INTERVAL_MS: int = 100
STATS_INTERVAL_MS: int = 500
ALPHA: float = 0.95
TEXT_FONT: tuple[str, int] = ("微软雅黑", 9)


@dataclass(frozen=True)
class StatsSnapshot:
    """从 SyncStats 抽出的只读快照。

    Attributes:
        today_count: 今日同步条数。
        last_sync: 上次同步时间字符串，或空字符串。
    """

    today_count: int
    last_sync: str


class FloatWindow:
    """无边框悬浮窗，显示状态动画和同步统计。"""

    def __init__(
        self,
        anim_dir: Path,
        state_provider: Callable[[], str],
        stats_provider: Callable[[], StatsSnapshot],
    ) -> None:
        """初始化悬浮窗配置。

        Args:
            anim_dir: 动画帧根目录。
            state_provider: 当前状态回调。
            stats_provider: 统计快照回调。

        Raises:
            FileNotFoundError: anim_dir、idle 目录或 idle 帧缺失。
        """
        self.anim_dir = Path(anim_dir)
        self.state_provider = state_provider
        self.stats_provider = stats_provider
        self._log = get_app_logger(__name__)
        self._validate_required_frames()
        self._warn_missing_optional_frames()
        self.root: tk.Tk | None = None
        self.canvas: tk.Canvas | None = None
        self.frames: dict[str, list[object]] = {}
        self.frame_idx = 0
        self._current_anim_state: str | None = None
        self._gui_thread: threading.Thread | None = None
        self._closed = True

    def run_threaded(self) -> None:
        """在独立 daemon 线程中创建窗口并启动 mainloop。"""
        if self._gui_thread is not None and self._gui_thread.is_alive():
            return
        self._closed = False
        self._gui_thread = threading.Thread(
            target=self._run,
            name="FloatWindowGUI",
            daemon=True,
        )
        self._gui_thread.start()

    def close(self) -> None:
        """请求关闭窗口；可从任意线程重复调用。"""
        if self._closed or self.root is None:
            self._closed = True
            return
        try:
            self.root.after(0, self._do_close)
        except (tk.TclError, RuntimeError):
            self._closed = True

    def is_alive(self) -> bool:
        """窗口是否仍在显示。

        Returns:
            True 表示窗口已创建且未关闭。
        """
        if self._closed or self.root is None:
            return False
        try:
            return bool(self.root.winfo_exists())
        except tk.TclError:
            return False

    def _run(self) -> None:
        try:
            self._build_window()
            self._load_frames()
            self._anim_loop()
            self._stats_loop()
            if self.root is not None:
                self.root.mainloop()
        except Exception:
            self._log.exception("FloatWindow GUI 线程异常")
        finally:
            self._closed = True
            self.root = None
            self.canvas = None

    def _build_window(self) -> None:
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self._try_set_window_attributes()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = sw - WINDOW_W - MARGIN_RIGHT
        y = sh - WINDOW_H - MARGIN_BOTTOM
        self.root.geometry(f"{WINDOW_W}x{WINDOW_H}+{x}+{y}")
        self.root.bind("<Escape>", lambda _event: self.close())
        self.canvas = tk.Canvas(
            self.root,
            width=WINDOW_W,
            height=WINDOW_H,
            highlightthickness=0,
            bg="white",
        )
        self.canvas.pack()
        self.root.deiconify()

    def _try_set_window_attributes(self) -> None:
        if self.root is None:
            return
        try:
            self.root.attributes("-alpha", ALPHA)
        except tk.TclError:
            self._log.warning("alpha 不支持，降级不透明")
        try:
            self.root.attributes("-toolwindow", True)
        except tk.TclError:
            self._log.exception("toolwindow 属性不支持")

    def _load_frames(self) -> None:
        self.frames = {}
        for state in STATES:
            frames = self._load_state_frames(state)
            if not frames:
                if state == STATE_IDLE:
                    raise FileNotFoundError("idle/ 必须含至少一帧 frame_*.png")
                self._log.warning("状态 %s 无动画帧，fallback 到 idle 首帧", state)
                frames = [self.frames[STATE_IDLE][0]]
            self.frames[state] = frames

    def _load_state_frames(self, state: str) -> list[object]:
        frames = []
        for frame_path in sorted((self.anim_dir / state).glob("frame_*.png")):
            try:
                image = Image.open(frame_path).convert("RGBA")
                frames.append(ImageTk.PhotoImage(image, master=self.root))
            except Exception:
                self._log.exception("加载帧 %s 失败", frame_path)
        return frames

    def _anim_loop(self) -> None:
        if self._closed or self.root is None or self.canvas is None:
            return
        try:
            state = self._safe_get_state()
            if state != self._current_anim_state:
                self.frame_idx = 0
                self._current_anim_state = state
            frames = self.frames[state]
            self.canvas.delete("anim")
            self.canvas.create_image(WINDOW_W // 2, WINDOW_H // 2 - 20, image=frames[self.frame_idx], tags="anim")
            self.frame_idx = (self.frame_idx + 1) % len(frames)
        except Exception:
            self._log.exception("动画循环异常")
        if not self._closed and self.root is not None:
            self.root.after(ANIM_INTERVAL_MS, self._anim_loop)

    def _stats_loop(self) -> None:
        if self._closed or self.root is None or self.canvas is None:
            return
        text = self._stats_text()
        try:
            self.canvas.delete("text")
            self.canvas.create_text(
                WINDOW_W // 2,
                WINDOW_H - 50,
                text=text,
                tags="text",
                font=TEXT_FONT,
                justify="center",
            )
        except tk.TclError:
            return
        if not self._closed and self.root is not None:
            self.root.after(STATS_INTERVAL_MS, self._stats_loop)

    def _stats_text(self) -> str:
        try:
            snapshot = self.stats_provider()
            last_sync = snapshot.last_sync or "—"
            return f"今日同步：{snapshot.today_count} 个\n上次：{last_sync}"
        except Exception:
            self._log.exception("stats_provider 调用失败")
            return "今日同步：—\n上次：—"

    def _safe_get_state(self) -> str:
        try:
            state = self.state_provider()
            if state in STATES:
                return state
        except Exception:
            self._log.exception("state_provider 调用失败")
        return STATE_IDLE

    def _do_close(self) -> None:
        if self._closed or self.root is None:
            return
        try:
            self.root.destroy()
        except tk.TclError:
            self._log.exception("销毁悬浮窗失败")
        self._closed = True

    def _validate_required_frames(self) -> None:
        if not self.anim_dir.is_dir():
            raise FileNotFoundError(self.anim_dir)
        idle_dir = self.anim_dir / STATE_IDLE
        if not idle_dir.is_dir():
            raise FileNotFoundError(idle_dir)
        if not list(idle_dir.glob("frame_*.png")):
            raise FileNotFoundError("idle/ 必须含至少一帧 frame_*.png")

    def _warn_missing_optional_frames(self) -> None:
        for state in (STATE_SYNCING, STATE_PAUSED, STATE_ERROR):
            state_dir = self.anim_dir / state
            if not state_dir.is_dir() or not list(state_dir.glob("frame_*.png")):
                self._log.warning("状态 %s 无动画帧，fallback 到 idle 首帧", state)

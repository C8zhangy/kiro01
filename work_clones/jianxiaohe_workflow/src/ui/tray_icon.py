"""系统托盘图标：Idle/Running 双态图标与中文菜单。"""
from __future__ import annotations

import logging
import threading
from enum import Enum
from typing import Callable

import pystray
from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)

_APP_NAME = "监小盒"
_ICON_SIZE = 16


class TrayState(Enum):
    """托盘图标状态。"""

    IDLE = "idle"
    RUNNING = "running"


class TrayIcon:
    """系统托盘图标管理器。"""

    def __init__(self, on_show: Callable[[], None], on_quit: Callable[[], None]) -> None:
        """
        初始化托盘图标。
        :param on_show: "显示主窗口"回调
        :param on_quit: "退出"回调
        """
        self._on_show = on_show
        self._on_quit = on_quit
        self._state = TrayState.IDLE
        self._lock = threading.RLock()
        self._started = False
        self._dispatcher = _resolve_tk_dispatcher(on_show, on_quit)
        self._icon = pystray.Icon(
            "jianxiaohe",
            _create_icon_image(self._state),
            _APP_NAME,
            pystray.Menu(
                pystray.MenuItem("显示主窗口", self._handle_show, default=True),
                pystray.MenuItem("退出", self._handle_quit),
            ),
        )

    def start(self) -> None:
        """启动托盘图标（非阻塞，内部起线程）。"""
        with self._lock:
            if self._started:
                return
            self._icon.run_detached()
            self._started = True
            logger.info("系统托盘图标已启动")

    def set_state(self, state: TrayState) -> None:
        """切换 Idle/Running 图标状态。"""
        if not isinstance(state, TrayState):
            raise ValueError(f"未知托盘状态: {state!r}")
        with self._lock:
            self._state = state
            self._icon.icon = _create_icon_image(state)
            logger.debug("系统托盘图标状态已切换: %s", state.value)

    def stop(self) -> None:
        """移除托盘图标并释放资源。"""
        with self._lock:
            if not self._started:
                return
            self._icon.stop()
            self._started = False
            logger.info("系统托盘图标已停止")

    def _handle_show(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._dispatch(self._on_show)

    def _handle_quit(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._dispatch(self._on_quit)

    def _dispatch(self, callback: Callable[[], None]) -> None:
        if threading.current_thread() is threading.main_thread() or self._dispatcher is None:
            callback()
            return
        self._dispatcher(callback)


def _create_icon_image(state: TrayState) -> Image.Image:
    """用 Pillow 生成对应状态的 16x16 图标。"""
    if not isinstance(state, TrayState):
        raise ValueError(f"未知托盘状态: {state!r}")
    image = Image.new("RGBA", (_ICON_SIZE, _ICON_SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    fill = (46, 204, 113, 255) if state is TrayState.IDLE else (245, 166, 35, 255)
    draw.ellipse((1, 1, 14, 14), fill=fill, outline=(45, 45, 45, 255), width=1)
    draw.ellipse((4, 3, 7, 6), fill=(255, 255, 255, 120))
    return image


def _resolve_tk_dispatcher(
    *callbacks: Callable[[], None],
) -> Callable[[Callable[[], None]], object] | None:
    """从回调归属对象中解析 tkinter 主线程分发器。"""
    for callback in callbacks:
        root = _find_tk_root(callback)
        if root is not None:
            return lambda func, root=root: root.after(0, func)
    return None


def _find_tk_root(callback: Callable[[], None]) -> object | None:
    """从绑定方法或闭包引用中查找可用的 tkinter root。"""
    owner = getattr(callback, "__self__", None)
    root = _extract_tk_root(owner)
    if root is not None:
        return root
    for cell in getattr(callback, "__closure__", None) or ():
        try:
            root = _extract_tk_root(cell.cell_contents)
        except ValueError:
            continue
        if root is not None:
            return root
    return None


def _extract_tk_root(value: object | None) -> object | None:
    """从对象本身或常见 root 属性中提取带 after 方法的对象。"""
    if value is None:
        return None
    if callable(getattr(value, "after", None)):
        return value
    for attr in ("_root", "root", "master"):
        candidate = getattr(value, attr, None)
        if callable(getattr(candidate, "after", None)):
            return candidate
    return None

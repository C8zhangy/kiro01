"""Windows system tray icon support."""
from __future__ import annotations
import logging
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional
import win32api
import win32con
import win32gui
from src.logger import get_app_logger
from src.gui.notify_throttle import NotifyThrottle
from src.gui.tray_menu import MenuItem, TrayMenu
WM_TRAY: int = win32con.WM_USER + 20
WM_RUN_MENU_CALLBACK: int = win32con.WM_APP + 1
NIM_SETVERSION: int = 4
NOTIFYICON_VERSION_4: int = 4
NIN_SELECT: int = win32con.WM_USER
NIN_KEYSELECT: int = win32con.WM_USER + 1
SINGLE_CLICK_DEFER_MS: int = 500
MAX_TOOLTIP_LENGTH: int = 127
MAX_NOTIFY_TITLE_LENGTH: int = 63
MAX_NOTIFY_MESSAGE_LENGTH: int = 255
ICON_TYPE_MAP: dict[str, int] = {"info": win32gui.NIIF_INFO, "warning": win32gui.NIIF_WARNING, "error": win32gui.NIIF_ERROR}
class TrayIcon:
    """基于 Shell_NotifyIcon 的托盘图标。"""
    WND_CLASS_NAME: str = "镜合TrayWnd"
    NID_ID: int = 1
    def __init__(
        self,
        icon_path: Path,
        tooltip: str = "镜合",
        on_left_click: Optional[Callable[[], None]] = None,
        on_double_click: Optional[Callable[[], None]] = None,
        on_right_click: Optional[Callable[[], None]] = None,
    ) -> None:
        """初始化托盘图标配置，但不注册到系统托盘。"""
        self._validate_icon_path(icon_path)
        self._validate_tooltip(tooltip)
        self._icon_path = Path(icon_path)
        self._tooltip = tooltip
        self.on_left_click = on_left_click
        self.on_double_click = on_double_click
        self.on_right_click = on_right_click
        self._menu: TrayMenu | None = None
        self.hwnd: int | None = None
        self._class_atom: int | str | None = None
        self._hinst: int | None = None
        self._hicon: object | None = None
        self._owns_hicon = False
        self._shown = False
        self._stop_flag = threading.Event()
        self._left_click_timer: threading.Timer | None = None
        self._timer_lock = threading.Lock()
        self._pending_menu_callbacks: deque[Callable[[], None]] = deque()
        self._menu_callback_lock = threading.Lock()
        self._notify_throttle = NotifyThrottle()
        self._log: logging.Logger = get_app_logger(__name__)
    def show(self) -> None:
        """注册图标到系统托盘，重复调用是空操作。"""
        if self._shown:
            return
        self._stop_flag.clear()
        try:
            self._class_atom = self._register_window_class()
            self.hwnd = self._create_hidden_window()
            self._hicon, self._owns_hicon = self._load_icon(self._icon_path)
            self._notify(win32gui.NIM_ADD, self._hicon, self._tooltip)
            self._set_version()
            self._shown = True
        except Exception as exc:
            self._cleanup_after_failed_show()
            if isinstance(exc, OSError):
                raise
            raise OSError(f"注册托盘图标失败: {exc}") from exc
    def hide(self) -> None:
        """从系统托盘移除图标；未 show 时调用是空操作。"""
        if not self._shown:
            return
        self._cancel_left_click_timer()
        self._delete_notify_icon()
        self._destroy_current_icon()
        self._destroy_window()
        self._unregister_window_class()
        self._shown = False
    def set_icon(self, icon_path: Path) -> None:
        """切换托盘图标。"""
        self._validate_icon_path(icon_path)
        if not self._shown:
            raise RuntimeError("调用 set_icon() 前必须先 show()")
        new_hicon, new_owns_hicon = self._load_icon(icon_path)
        try:
            self._notify(win32gui.NIM_MODIFY, new_hicon, self._tooltip)
        except Exception:
            self._destroy_icon(new_hicon, new_owns_hicon)
            raise
        old_hicon = self._hicon
        old_owns_hicon = self._owns_hicon
        self._hicon = new_hicon
        self._owns_hicon = new_owns_hicon
        self._icon_path = Path(icon_path)
        self._destroy_icon(old_hicon, old_owns_hicon)
    def set_tooltip(self, text: str) -> None:
        """切换托盘悬停提示文本。"""
        self._validate_tooltip(text)
        if not self._shown:
            raise RuntimeError("调用 set_tooltip() 前必须先 show()")
        self._notify(win32gui.NIM_MODIFY, self._hicon, text)
        self._tooltip = text
    def run(self) -> None:
        """进入消息循环，阻塞当前线程直到 stop()。"""
        if not self._shown:
            raise RuntimeError("调用 run() 前必须先 show()")
        while not self._stop_flag.is_set():
            rc = win32gui.PeekMessage(None, 0, 0, win32con.PM_REMOVE)
            if rc[0]:
                win32gui.TranslateMessage(rc[1])
                win32gui.DispatchMessage(rc[1])
            else:
                time.sleep(0.02)
    def stop(self) -> None:
        """请求退出 run() 循环，可从其他线程安全调用。"""
        self._stop_flag.set()
    def post_callback(self, callback: "Callable[[], None]") -> None:
        """从任意线程将回调投递到主线程消息循环执行。"""
        self._queue_menu_callback(callback)

    def set_menu(self, menu: TrayMenu | None) -> None:
        """绑定或解除右键菜单。"""
        self._menu = menu
        """绑定或解除右键菜单。"""
        self._menu = menu
    def notify(self, title: str, message: str, icon_type: str = "info", timeout_seconds: int = 5) -> bool:
        """显示系统托盘气泡通知。"""
        if icon_type not in ICON_TYPE_MAP:
            raise ValueError(f"icon_type 必须是 info/warning/error，收到: {icon_type!r}")
        if not self._shown or self.hwnd is None:
            self._log.warning("托盘未显示，跳过通知")
            return False
        key = f"{title}|{message}"
        if not self._notify_throttle.should_send(key):
            self._log.debug("气泡通知被节流：%s - %s", title, message[:50])
            return False
        flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP | win32gui.NIF_INFO
        nid = (
            self.hwnd, self.NID_ID, flags, WM_TRAY, self._hicon, self._tooltip,
            message[:MAX_NOTIFY_MESSAGE_LENGTH], timeout_seconds * 1000,
            title[:MAX_NOTIFY_TITLE_LENGTH], ICON_TYPE_MAP[icon_type],
        )
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid)
        except Exception as exc:
            self._notify_throttle.reset(key)
            self._log.exception("发送气泡通知失败：%s", exc)
            return False
        self._log.debug("气泡通知已发送：%s - %s", title, message[:50])
        return True
    def _register_window_class(self) -> int | str:
        self._hinst = win32api.GetModuleHandle(None)
        wc = win32gui.WNDCLASS()
        wc.hInstance = self._hinst
        wc.lpfnWndProc = self._wnd_proc
        wc.lpszClassName = self.WND_CLASS_NAME
        try:
            return win32gui.RegisterClass(wc)
        except win32gui.error as exc:
            if self._get_winerror(exc) == 1410:
                return self.WND_CLASS_NAME
            raise
    def _create_hidden_window(self) -> int:
        hwnd = win32gui.CreateWindow(self._class_atom, "", 0, 0, 0, 0, 0, 0, 0, self._hinst, None)
        if not hwnd:
            raise OSError("CreateWindow 失败")
        return hwnd
    def _load_icon(self, icon_path: Path) -> tuple[object, bool]:
        cx = win32api.GetSystemMetrics(win32con.SM_CXSMICON)
        cy = win32api.GetSystemMetrics(win32con.SM_CYSMICON)
        try:
            hicon = win32gui.LoadImage(0, str(icon_path), win32con.IMAGE_ICON, cx, cy, win32con.LR_LOADFROMFILE)
        except Exception as exc:
            self._log.warning("加载 ICO 失败 (%s)，降级到系统默认图标", exc)
            return self._load_default_icon()
        if not hicon:
            self._log.warning("加载 ICO 失败，降级到系统默认图标")
            return self._load_default_icon()
        return hicon, True
    def _load_default_icon(self) -> tuple[object, bool]:
        hicon = win32gui.LoadIcon(0, win32con.IDI_APPLICATION)
        if not hicon:
            raise OSError("LoadIcon IDI_APPLICATION 失败")
        return hicon, False
    def _notify(self, action: int, hicon: object | None, tooltip: str) -> None:
        if self.hwnd is None:
            raise RuntimeError("托盘窗口尚未创建")
        flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
        nid = (self.hwnd, self.NID_ID, flags, WM_TRAY, hicon, tooltip)
        win32gui.Shell_NotifyIcon(action, nid)
    def _set_version(self) -> None:
        """设置通知图标版本，失败时仅记录 warning。"""
        if self.hwnd is None:
            self._log.warning("托盘窗口尚未创建，跳过 NIM_SETVERSION")
            return
        nid = (self.hwnd, self.NID_ID, 0, 0, 0, "", "", NOTIFYICON_VERSION_4, "", 0)
        try:
            win32gui.Shell_NotifyIcon(NIM_SETVERSION, nid)
        except Exception as exc:
            self._log.warning("Shell_NotifyIcon NIM_SETVERSION 失败: %s", exc)
    def _delete_notify_icon(self) -> None:
        if self.hwnd is None:
            return
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (self.hwnd, self.NID_ID))
        except Exception as exc:
            self._log.warning("Shell_NotifyIcon NIM_DELETE 失败: %s", exc)
    def _destroy_current_icon(self) -> None:
        self._destroy_icon(self._hicon, self._owns_hicon)
        self._hicon = None
        self._owns_hicon = False
    def _destroy_icon(self, hicon: object | None, owns_hicon: bool) -> None:
        if hicon is None or not owns_hicon:
            return
        try:
            win32gui.DestroyIcon(hicon)
        except Exception as exc:
            self._log.warning("DestroyIcon 失败: %s", exc)
    def _destroy_window(self) -> None:
        if self.hwnd is None:
            return
        try:
            win32gui.DestroyWindow(self.hwnd)
        except Exception as exc:
            self._log.warning("DestroyWindow 失败: %s", exc)
        self.hwnd = None
    def _unregister_window_class(self) -> None:
        if self._class_atom is None:
            return
        try:
            win32gui.UnregisterClass(self._class_atom, self._hinst)
        except Exception as exc:
            self._log.warning("UnregisterClass 失败: %s", exc)
        self._class_atom = None
        self._hinst = None
    def _cleanup_after_failed_show(self) -> None:
        self._destroy_current_icon()
        self._destroy_window()
        self._unregister_window_class()
        self._shown = False
    def _wnd_proc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_TRAY:
            self._handle_tray_message(wparam, lparam)
        elif msg == WM_RUN_MENU_CALLBACK:
            self._run_pending_menu_callback()
            return 0
        elif msg == win32con.WM_DESTROY:
            win32gui.PostQuitMessage(0)
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _handle_tray_message(self, _wparam: int, lparam: int) -> None:
        event = self._notification_event(lparam)
        if event in (win32con.WM_LBUTTONUP, NIN_SELECT, NIN_KEYSELECT):
            self._defer_left_click()
        elif event == win32con.WM_LBUTTONDBLCLK:
            self._cancel_left_click_timer()
            self._safe_call(self.on_double_click)
        elif event in (win32con.WM_RBUTTONUP, win32con.WM_CONTEXTMENU):
            if self._menu is not None:
                self._show_menu()
            else:
                self._safe_call(self.on_right_click)

    @staticmethod
    def _notification_event(lparam: int) -> int:
        """兼容 NOTIFYICON_VERSION_4 和旧版托盘回调的事件编码。"""
        return int(lparam) & 0xFFFF
    def _show_menu(self) -> None:
        if self._menu is None or self.hwnd is None:
            return
        try:
            x, y = win32gui.GetCursorPos()
            callback = self._menu.show(self.hwnd, x, y, execute_callback=False)
            self._queue_menu_callback(callback)
        except Exception:
            self._log.exception("弹出菜单失败")
    def _queue_menu_callback(self, callback: Callable[[], None] | None) -> None:
        if callback is None or self.hwnd is None:
            return
        with self._menu_callback_lock:
            self._pending_menu_callbacks.append(callback)
        win32gui.PostMessage(self.hwnd, WM_RUN_MENU_CALLBACK, 0, 0)
    def _run_pending_menu_callback(self) -> None:
        with self._menu_callback_lock:
            if not self._pending_menu_callbacks:
                return
            callback = self._pending_menu_callbacks.popleft()
        self._safe_call(callback)
    def _defer_left_click(self) -> None:
        with self._timer_lock:
            if self._left_click_timer is not None:
                self._left_click_timer.cancel()
            self._left_click_timer = threading.Timer(SINGLE_CLICK_DEFER_MS / 1000.0, self._fire_left_click)
            self._left_click_timer.daemon = True
            self._left_click_timer.start()
    def _cancel_left_click_timer(self) -> None:
        with self._timer_lock:
            if self._left_click_timer is not None:
                self._left_click_timer.cancel()
                self._left_click_timer = None
    def _fire_left_click(self) -> None:
        with self._timer_lock:
            self._left_click_timer = None
        self._safe_call(self.on_left_click)
    def _safe_call(self, callback: Optional[Callable[[], None]]) -> None:
        if callback is None:
            return
        try:
            callback()
        except Exception:
            self._log.exception("托盘回调异常")
    @staticmethod
    def _validate_icon_path(icon_path: Path) -> None:
        if not Path(icon_path).exists():
            raise FileNotFoundError(icon_path)
    @staticmethod
    def _validate_tooltip(tooltip: str) -> None:
        if len(tooltip) > MAX_TOOLTIP_LENGTH:
            raise ValueError("tooltip 最长 127 字符")
    @staticmethod
    def _get_winerror(exc: BaseException) -> int | None:
        code = getattr(exc, "winerror", None)
        if code is not None:
            return int(code)
        if exc.args:
            return int(exc.args[0])
        return None

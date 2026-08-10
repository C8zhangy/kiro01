from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from types import TracebackType
from typing import Any, NoReturn

from bootstrap.logging_center import get_logger


MUTEX_NAME: str = "Global\\JianXiaoHe_SingleInstance"
ERROR_ALREADY_EXISTS: int = 183
MB_OK: int = 0x00000000
MB_ICONWARNING: int = 0x00000030
MB_SYSTEMMODAL: int = 0x00001000

LOGGER = get_logger("bootstrap.mutex_guard")
_KERNEL32: Any | None = None
_USER32: Any | None = None


class MutexGuard:
    """Windows 命名 Mutex 单例守卫。上下文管理器协议。"""

    def __init__(self) -> None:
        """初始化守卫状态，尚不创建 Mutex 句柄。"""
        self._handle: int | None = None
        self._owns_mutex = False

    def acquire(self) -> bool:
        """尝试获取 Mutex。成功返回 True，已有实例返回 False。"""
        if self._handle is not None and self._owns_mutex:
            return True
        kernel32 = _kernel32()
        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, True, MUTEX_NAME)
        last_error = ctypes.get_last_error()
        if not handle:
            raise OSError(last_error, f"获取 Mutex 失败：{MUTEX_NAME}")
        if last_error == ERROR_ALREADY_EXISTS:
            _close_handle(handle)
            LOGGER.debug("获取 Mutex 失败，已有实例运行：%s", MUTEX_NAME)
            return False
        self._handle = handle
        self._owns_mutex = True
        LOGGER.debug("获取 Mutex 成功：%s", MUTEX_NAME)
        return True

    def release(self) -> None:
        """释放 Mutex 句柄。"""
        if self._handle is None:
            return
        handle = self._handle
        self._handle = None
        release_error = 0
        try:
            if self._owns_mutex and not _kernel32().ReleaseMutex(handle):
                release_error = ctypes.get_last_error()
        finally:
            self._owns_mutex = False
            _close_handle(handle)
        if release_error:
            raise OSError(release_error, f"释放 Mutex 失败：{MUTEX_NAME}")
        LOGGER.debug("释放 Mutex：%s", MUTEX_NAME)

    def __enter__(self) -> "MutexGuard":
        """进入上下文时获取 Mutex，重复启动则弹窗退出。"""
        if not self.acquire():
            show_duplicate_warning()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """退出上下文时释放 Mutex。"""
        self.release()


def show_duplicate_warning() -> NoReturn:
    """弹出中文 MessageBoxW 提示已有实例运行，随后 sys.exit(1)。"""
    title = "监小盒"
    message = "监小盒程序已在运行，请勿重复启动。"
    LOGGER.warning("检测到重复启动，显示提示弹窗")
    _message_box(message, title)
    sys.exit(1)


def ensure_single_instance() -> MutexGuard:
    """入口调用：获取 Mutex 或弹窗退出。返回 guard 供主流程持有。"""
    guard = MutexGuard()
    if not guard.acquire():
        show_duplicate_warning()
    return guard


def _kernel32() -> Any:
    global _KERNEL32
    if _KERNEL32 is None:
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        dll.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        dll.CreateMutexW.restype = wintypes.HANDLE
        dll.ReleaseMutex.argtypes = [wintypes.HANDLE]
        dll.ReleaseMutex.restype = wintypes.BOOL
        dll.CloseHandle.argtypes = [wintypes.HANDLE]
        dll.CloseHandle.restype = wintypes.BOOL
        _KERNEL32 = dll
    return _KERNEL32


def _user32() -> Any:
    global _USER32
    if _USER32 is None:
        dll = ctypes.WinDLL("user32", use_last_error=True)
        dll.MessageBoxW.argtypes = [
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.UINT,
        ]
        dll.MessageBoxW.restype = ctypes.c_int
        _USER32 = dll
    return _USER32


def _message_box(message: str, title: str) -> int:
    flags = MB_OK | MB_ICONWARNING | MB_SYSTEMMODAL
    result = _user32().MessageBoxW(None, message, title, flags)
    if result == 0:
        LOGGER.error("重复启动提示弹窗失败：%s", ctypes.get_last_error())
    return int(result)


def _close_handle(handle: int) -> None:
    if not _kernel32().CloseHandle(handle):
        raise OSError(ctypes.get_last_error(), "关闭 Win32 句柄失败")

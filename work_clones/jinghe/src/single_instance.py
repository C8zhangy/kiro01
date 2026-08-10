"""Windows single-instance mutex guard."""

from __future__ import annotations

import ctypes
import sys

from src.logger import get_app_logger

ERROR_ALREADY_EXISTS: int = 183
MUTEX_NAME: str = "Global\\镜合_SingleInstance"


class SingleInstance:
    """使用 Windows 命名 Mutex 确保只有一个实例运行。

    Args:
        mutex_name: Mutex 名称。
    """

    def __init__(self, mutex_name: str = MUTEX_NAME) -> None:
        self._mutex_name = mutex_name
        self._handle: int | None = None
        self._is_first = True
        self._log = get_app_logger(__name__)

    def acquire(self) -> bool:
        """尝试获取 Mutex。

        Returns:
            True 表示获取成功，False 表示已有实例运行。
        """
        if sys.platform != "win32":
            self._is_first = True
            return True
        if self._handle is not None:
            return self._is_first

        kernel32 = ctypes.windll.kernel32
        kernel32.SetLastError(0)
        handle = kernel32.CreateMutexW(None, False, self._mutex_name)
        last_error = kernel32.GetLastError()
        if not handle:
            raise ctypes.WinError(last_error)

        self._handle = handle
        if last_error == ERROR_ALREADY_EXISTS:
            self._is_first = False
            self._log.info("检测到已有实例运行（Mutex 已存在）")
            return False

        self._is_first = True
        self._log.info("单实例锁获取成功")
        return True

    def release(self) -> None:
        """释放 Mutex 句柄；重复调用是空操作。"""
        if self._handle is None:
            return
        ctypes.windll.kernel32.CloseHandle(self._handle)
        self._handle = None

    @property
    def is_running(self) -> bool:
        """是否已有另一个实例在运行。"""
        return not self._is_first

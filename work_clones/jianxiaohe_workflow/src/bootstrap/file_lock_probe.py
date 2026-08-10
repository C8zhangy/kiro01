from __future__ import annotations

import ctypes
import shutil
from ctypes import wintypes
from pathlib import Path
from typing import Any

from bootstrap.logging_center import get_logger


GENERIC_READ: int = 0x80000000
OPEN_EXISTING: int = 3
FILE_ATTRIBUTE_NORMAL: int = 0x00000080
INVALID_HANDLE_VALUE: int = ctypes.c_void_p(-1).value
ERROR_FILE_NOT_FOUND: int = 2
ERROR_PATH_NOT_FOUND: int = 3
ERROR_SHARING_VIOLATION: int = 32
ERROR_LOCK_VIOLATION: int = 33

LOGGER = get_logger("bootstrap.file_lock_probe")
_KERNEL32: Any | None = None


class InsufficientDiskSpaceError(OSError):
    """磁盘空间不足异常，携带 available/required 字段。"""

    available: int
    required: int

    def __init__(self, available: int, required: int) -> None:
        """保存可用/所需字节数并生成可读错误消息。"""
        self.available = available
        self.required = required
        message = (
            f"磁盘空间不足：可用 {_format_gb(available)}，"
            f"需要 {_format_gb(required)}"
        )
        super().__init__(message)


def is_file_locked(path: Path) -> bool:
    """
    检测文件是否被其他进程占用（Windows 独占锁检测）。
    不存在的文件返回 False。
    """
    file_path = Path(path)
    if not file_path.exists():
        return False
    LOGGER.debug("检测文件占用：%s", file_path)
    ctypes.set_last_error(0)
    handle = _kernel32().CreateFileW(
        str(file_path),
        GENERIC_READ,
        0,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    if handle == INVALID_HANDLE_VALUE:
        return _handle_open_failure(file_path, ctypes.get_last_error())
    _close_handle(handle)
    LOGGER.debug("文件未被占用：%s", file_path)
    return False


def check_disk_space(target_dir: Path, required_bytes: int) -> None:
    """
    检查 target_dir 所在磁盘剩余空间是否 >= required_bytes。
    不足时抛出 InsufficientDiskSpaceError。
    """
    if required_bytes < 0:
        raise ValueError("required_bytes 不能为负数")
    directory = Path(target_dir)
    if not directory.exists():
        raise FileNotFoundError(f"目标目录不存在：{directory}")
    if not directory.is_dir():
        raise NotADirectoryError(f"目标路径不是目录：{directory}")
    available = shutil.disk_usage(directory).free
    if available < required_bytes:
        LOGGER.warning(
            "磁盘空间不足：target_dir=%s available=%s required=%s",
            directory,
            available,
            required_bytes,
        )
        raise InsufficientDiskSpaceError(available, required_bytes)
    LOGGER.debug("磁盘空间检查通过：target_dir=%s required=%s", directory, required_bytes)


def _kernel32() -> Any:
    global _KERNEL32
    if _KERNEL32 is None:
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        dll.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        dll.CreateFileW.restype = wintypes.HANDLE
        dll.CloseHandle.argtypes = [wintypes.HANDLE]
        dll.CloseHandle.restype = wintypes.BOOL
        _KERNEL32 = dll
    return _KERNEL32


def _handle_open_failure(file_path: Path, error_code: int) -> bool:
    if error_code in (ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND):
        return False
    if error_code in (ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION):
        LOGGER.warning("文件被占用：%s", file_path)
        return True
    raise OSError(error_code, f"文件占用检测失败：{file_path}")


def _close_handle(handle: int) -> None:
    if not _kernel32().CloseHandle(handle):
        raise OSError(ctypes.get_last_error(), "关闭 Win32 句柄失败")


def _format_gb(value: int) -> str:
    return f"{value / (1024**3):.2f} GB"

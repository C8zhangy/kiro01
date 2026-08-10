"""Windows metadata helpers for sync operations."""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

from src.utils.paths import to_long_path

try:
    import pywintypes
    import win32api
    import win32con
    import win32file

    HAS_WIN32 = True
except ImportError:
    pywintypes = None
    win32api = None
    win32con = None
    win32file = None
    HAS_WIN32 = False

logger = logging.getLogger(__name__)


def copy_metadata(src: Path, dst: Path, has_win32: bool | None = None) -> None:
    """Copy portable and Windows-specific file metadata."""
    shutil.copystat(to_long_path(src), to_long_path(dst), follow_symlinks=False)
    if has_win32 is None:
        has_win32 = HAS_WIN32
    if not has_win32:
        logger.warning("pywin32 不可用，跳过 Windows 专属属性复制：%s", src)
        return
    try:
        attrs = win32api.GetFileAttributes(to_long_path(src))
        win32api.SetFileAttributes(to_long_path(dst), attrs)
        _copy_creation_time(src, dst)
    except Exception as exc:
        logger.warning("复制 Windows 文件属性失败：%s -> %s | %s", src, dst, exc)


def _copy_creation_time(src: Path, dst: Path) -> None:
    creation_time = pywintypes.Time(os.path.getctime(to_long_path(src)))
    handle = win32file.CreateFile(
        to_long_path(dst),
        win32con.GENERIC_WRITE,
        win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
        None,
        win32con.OPEN_EXISTING,
        win32con.FILE_ATTRIBUTE_NORMAL,
        None,
    )
    try:
        win32file.SetFileTime(handle, creation_time, None, None)
    finally:
        handle.Close()

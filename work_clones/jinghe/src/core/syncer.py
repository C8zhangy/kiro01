"""Single-file synchronization operations."""

from __future__ import annotations

import logging
import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Optional

from src.core.syncer_attrs import HAS_WIN32, copy_metadata
from src.utils.paths import to_long_path

try:
    from send2trash import send2trash as _send2trash
except ImportError:
    _send2trash = None

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    """单次同步操作结果。

    Attributes:
        success: 操作是否成功完成。
        bytes_copied: 已复制的字节数。
        error: 失败时的异常对象，成功时为 None。
        partial: 是否被中途停止。
        offset: 中断时的文件偏移。
    """

    success: bool
    bytes_copied: int = 0
    error: Optional[Exception] = None
    partial: bool = False
    offset: int = 0


class Syncer:
    """单文件级同步执行器。

    负责文件的复制、删除、重命名、目录管理。
    """

    TMP_SUFFIX: str = ".镜合tmp"

    def __init__(
        self,
        delete_strategy: str = "recycle",
        chunk_size: int = 4 * 1024 * 1024,
    ) -> None:
        """初始化同步执行器。

        Args:
            delete_strategy: 删除策略 "recycle" 或 "permanent"。
            chunk_size: 复制时的分块大小（字节）。
        """
        self.delete_strategy = delete_strategy
        self.chunk_size = chunk_size

    def copy_file(
        self,
        src: Path,
        dst: Path,
        stop_flag: Optional[Event] = None,
        resume: bool = True,
    ) -> SyncResult:
        """复制单个文件（支持断点续传）。

        Args:
            src: 源文件绝对路径。
            dst: 目标文件绝对路径。
            stop_flag: 可选的停止信号。
            resume: 是否启用断点续传。

        Returns:
            SyncResult。
        """
        tmp_path = self._tmp_path(dst)
        bytes_copied = 0
        try:
            os.makedirs(to_long_path(dst.parent), exist_ok=True)
            bytes_copied = self._prepare_resume(src, tmp_path, resume)
            mode = "ab" if bytes_copied else "wb"
            with open(to_long_path(src), "rb") as src_file:
                src_file.seek(bytes_copied)
                with open(to_long_path(tmp_path), mode) as tmp_file:
                    while True:
                        if stop_flag is not None and stop_flag.is_set():
                            return SyncResult(False, bytes_copied, partial=True, offset=bytes_copied)
                        chunk = src_file.read(self.chunk_size)
                        if not chunk:
                            break
                        tmp_file.write(chunk)
                        bytes_copied += len(chunk)
                        if stop_flag is not None and stop_flag.is_set():
                            return SyncResult(False, bytes_copied, partial=True, offset=bytes_copied)
                    tmp_file.flush()
                    os.fsync(tmp_file.fileno())
            os.replace(to_long_path(tmp_path), to_long_path(dst))
            self._copy_metadata(src, dst)
            if not self._verify(src, dst):
                return SyncResult(False, bytes_copied, OSError("copy verification failed"))
            return SyncResult(True, bytes_copied=bytes_copied)
        except OSError as exc:
            self._cleanup_tmp(tmp_path)
            return SyncResult(False, bytes_copied=bytes_copied, error=exc, offset=bytes_copied)

    def copy_symlink(self, src: Path, dst: Path) -> SyncResult:
        """复制符号链接。

        Args:
            src: 源符号链接路径。
            dst: 目标路径。

        Returns:
            SyncResult。
        """
        try:
            target = os.readlink(to_long_path(src))
            target_is_directory = os.path.isdir(to_long_path(src))
            os.makedirs(to_long_path(dst.parent), exist_ok=True)
            os.symlink(target, to_long_path(dst), target_is_directory=target_is_directory)
            return SyncResult(True)
        except OSError as exc:
            return SyncResult(False, error=exc)

    def delete_file(self, path: Path) -> SyncResult:
        """删除单个文件。

        Args:
            path: 要删除的文件绝对路径。

        Returns:
            SyncResult。
        """
        try:
            self._make_writable(path)
            if self.delete_strategy == "recycle":
                self._send_to_trash_or_delete(path, is_dir=False)
            else:
                os.unlink(to_long_path(path))
            return SyncResult(True)
        except OSError as exc:
            return SyncResult(False, error=exc)

    def rename(self, src: Path, dst: Path) -> SyncResult:
        """重命名/移动文件。

        Args:
            src: 原路径。
            dst: 新路径。

        Returns:
            SyncResult。
        """
        try:
            os.makedirs(to_long_path(dst.parent), exist_ok=True)
            os.replace(to_long_path(src), to_long_path(dst))
            return SyncResult(True)
        except OSError as exc:
            return SyncResult(False, error=exc)

    def make_dir(self, path: Path) -> SyncResult:
        """创建目录（含父目录）。

        Args:
            path: 要创建的目录路径。

        Returns:
            SyncResult。
        """
        try:
            os.makedirs(to_long_path(path), exist_ok=True)
            return SyncResult(True)
        except OSError as exc:
            return SyncResult(False, error=exc)

    def remove_dir(self, path: Path, recursive: bool = False) -> SyncResult:
        """删除目录。

        Args:
            path: 要删除的目录路径。
            recursive: 是否递归删除非空目录。

        Returns:
            SyncResult。
        """
        try:
            if not recursive:
                os.rmdir(to_long_path(path))
            elif self.delete_strategy == "recycle":
                self._send_to_trash_or_delete(path, is_dir=True)
            else:
                shutil.rmtree(to_long_path(path))
            return SyncResult(True)
        except OSError as exc:
            return SyncResult(False, error=exc)

    def _send_to_trash_or_delete(self, path: Path, is_dir: bool) -> None:
        try:
            if _send2trash is None:
                raise RuntimeError("send2trash is unavailable")
            _send2trash(to_long_path(path))
        except Exception as exc:
            logger.warning("回收站删除失败，改为永久删除：%s | %s", path, exc)
            if is_dir:
                shutil.rmtree(to_long_path(path))
            else:
                os.unlink(to_long_path(path))

    def _copy_metadata(self, src: Path, dst: Path) -> None:
        """复制文件元数据（属性和时间）。

        Args:
            src: 源文件路径。
            dst: 目标文件路径。
        """
        copy_metadata(src, dst, HAS_WIN32)

    def _verify(self, src: Path, dst: Path) -> bool:
        """快速校验复制结果。

        Args:
            src: 源文件。
            dst: 目标文件。

        Returns:
            True 表示校验通过。
        """
        src_stat = os.stat(to_long_path(src))
        dst_stat = os.stat(to_long_path(dst))
        return src_stat.st_size == dst_stat.st_size and abs(src_stat.st_mtime - dst_stat.st_mtime) <= 2.0

    def _make_writable(self, path: Path) -> None:
        try:
            os.chmod(to_long_path(path), stat.S_IWRITE)
        except FileNotFoundError:
            raise
        except OSError:
            logger.debug("去除只读属性失败，继续尝试删除：%s", path)

    def _cleanup_tmp(self, tmp_path: Path) -> None:
        try:
            if os.path.exists(to_long_path(tmp_path)):
                os.unlink(to_long_path(tmp_path))
        except OSError:
            logger.warning("清理临时文件失败：%s", tmp_path)

    def _tmp_path(self, dst: Path) -> Path:
        return dst.with_name(dst.name + self.TMP_SUFFIX)

    def _prepare_resume(self, src: Path, tmp_path: Path, resume: bool) -> int:
        if not resume:
            self._cleanup_tmp(tmp_path)
            return 0
        if not os.path.exists(to_long_path(tmp_path)):
            return 0
        offset = os.path.getsize(to_long_path(tmp_path))
        if offset > os.path.getsize(to_long_path(src)):
            self._cleanup_tmp(tmp_path)
            return 0
        return offset

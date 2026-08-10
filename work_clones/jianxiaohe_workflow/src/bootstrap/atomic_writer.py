from __future__ import annotations

import os
import threading
from pathlib import Path
from types import TracebackType
from typing import BinaryIO


_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[Path, threading.Lock] = {}


class AtomicWriter:
    """原子文件写入器：写入 .tmp 临时文件，完成后 os.replace 到目标路径。"""

    def __init__(self, target_path: Path) -> None:
        """保存目标路径并计算当前进程专属 .tmp 路径。"""
        self.target_path = Path(target_path)
        self.tmp_path = self.target_path.with_name(
            f"{self.target_path.name}.{os.getpid()}.tmp"
        )
        self._file_obj: BinaryIO | None = None
        self._path_lock = _path_lock_for(self.target_path)

    def __enter__(self) -> BinaryIO:
        """打开 .tmp 文件用于写入。"""
        self._path_lock.acquire()
        try:
            self.target_path.parent.mkdir(parents=True, exist_ok=True)
            self._file_obj = self.tmp_path.open("wb")
            return self._file_obj
        except Exception:
            self._path_lock.release()
            raise

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """无异常则 os.replace；有异常则删除 .tmp。"""
        try:
            if exc_type is None:
                self._commit()
                return
            self._close_file()
            if self.tmp_path.exists():
                self.tmp_path.unlink()
        finally:
            self._file_obj = None
            self._path_lock.release()

    def _commit(self) -> None:
        self._flush_and_close()
        try:
            os.replace(self.tmp_path, self.target_path)
        except OSError:
            if self.tmp_path.exists():
                self.tmp_path.unlink()
            raise

    def _flush_and_close(self) -> None:
        file_obj = self._require_file()
        file_obj.flush()
        os.fsync(file_obj.fileno())
        self._close_file()

    def _close_file(self) -> None:
        if self._file_obj is not None and not self._file_obj.closed:
            self._file_obj.close()

    def _require_file(self) -> BinaryIO:
        if self._file_obj is None:
            raise RuntimeError("AtomicWriter 未打开临时文件")
        return self._file_obj


def _path_lock_for(target_path: Path) -> threading.Lock:
    resolved = target_path.expanduser().resolve(strict=False)
    with _LOCKS_GUARD:
        path_lock = _PATH_LOCKS.get(resolved)
        if path_lock is None:
            path_lock = threading.Lock()
            _PATH_LOCKS[resolved] = path_lock
        return path_lock

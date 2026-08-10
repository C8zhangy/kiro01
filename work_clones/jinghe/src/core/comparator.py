"""File metadata snapshots and folder scanning."""

from __future__ import annotations

import hashlib
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from src.core.filter import ExcludeFilter

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class FileMetadata:
    """文件元数据快照。

    Attributes:
        rel_path: 相对根目录的路径，统一用 "/" 分隔。
        size: 文件大小（字节），目录为 0。
        mtime: 最后修改时间（Unix 时间戳 float）。
        is_dir: 是否为目录。
        is_symlink: 是否为符号链接。
        attributes: Windows 文件属性位（FILE_ATTRIBUTE_* 组合）。
    """

    rel_path: str
    size: int
    mtime: float
    is_dir: bool
    is_symlink: bool
    attributes: int


class FolderScanner:
    """文件夹递归扫描器。

    使用 os.scandir 高效扫描，支持排除过滤、权限容错、符号链接循环检测。
    """

    def __init__(self, root: Path, exclude_filter: ExcludeFilter) -> None:
        """初始化扫描器。

        Args:
            root: 要扫描的根目录（绝对路径）。
            exclude_filter: 排除过滤器实例。
        """
        self.root = root
        self.exclude_filter = exclude_filter

    def scan(self) -> dict[str, FileMetadata]:
        """递归扫描，返回完整结果。

        Returns:
            所有未被排除的文件和目录的元数据字典。

        Raises:
            FileNotFoundError: root 目录不存在时。
        """
        return {metadata.rel_path: metadata for metadata in self.scan_iter()}

    def scan_iter(self) -> Iterator[FileMetadata]:
        """流式扫描，逐个产出 FileMetadata。

        Yields:
            FileMetadata 对象。

        Raises:
            FileNotFoundError: root 目录不存在时。
        """
        if not self.root.exists():
            raise FileNotFoundError(self.root)

        count = 0
        stack = [self.root]
        visited_dirs = self._initial_visited_dirs()

        while stack:
            current_dir = stack.pop()
            for entry in self._iter_entries(current_dir):
                metadata = self._metadata_for_entry(entry)
                if metadata is None:
                    continue
                yield metadata
                count += 1
                if count % 1000 == 0:
                    time.sleep(0)
                if metadata.is_dir:
                    child_dir = Path(entry.path)
                    if self._mark_visited(child_dir, visited_dirs):
                        stack.append(child_dir)

    def _initial_visited_dirs(self) -> set[tuple[int, int]]:
        try:
            stat_result = self.root.stat()
        except OSError as exc:
            logger.warning("无法读取根目录元数据，跳过循环检测：%s | %s", self.root, exc)
            return set()
        return self._inode_key(stat_result)

    def _iter_entries(self, directory: Path) -> Iterator[os.DirEntry[str]]:
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    yield entry
        except PermissionError as exc:
            logger.warning("跳过无权限目录：%s | %s", directory, exc)
        except OSError as exc:
            logger.warning("跳过无法扫描目录：%s | %s", directory, exc)

    def _metadata_for_entry(self, entry: os.DirEntry[str]) -> FileMetadata | None:
        path = Path(entry.path)
        if self.exclude_filter.is_excluded(path, self.root):
            return None

        try:
            stat_result = entry.stat(follow_symlinks=False)
            is_symlink = entry.is_symlink()
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError as exc:
            logger.warning("跳过无法读取元数据的条目：%s | %s", path, exc)
            return None

        rel_path = path.relative_to(self.root).as_posix()
        return FileMetadata(
            rel_path=rel_path,
            size=0 if is_dir else stat_result.st_size,
            mtime=stat_result.st_mtime,
            is_dir=is_dir,
            is_symlink=is_symlink,
            attributes=getattr(stat_result, "st_file_attributes", 0),
        )

    def _mark_visited(self, directory: Path, visited_dirs: set[tuple[int, int]]) -> bool:
        try:
            stat_result = directory.stat(follow_symlinks=False)
        except OSError as exc:
            logger.warning("跳过无法读取元数据的目录：%s | %s", directory, exc)
            return False

        key = self._inode_key(stat_result)
        if not key or key.issubset(visited_dirs):
            return not key
        visited_dirs.update(key)
        return True

    def _inode_key(self, stat_result: os.stat_result) -> set[tuple[int, int]]:
        inode = getattr(stat_result, "st_ino", 0)
        device = getattr(stat_result, "st_dev", 0)
        if not inode:
            return set()
        return {(device, inode)}


@dataclass
class DiffResult:
    """双向扫描比对结果。

    Attributes:
        only_in_a: 仅在 A 侧存在的相对路径列表。
        only_in_b: 仅在 B 侧存在的相对路径列表。
        both_diff: 两边都有但内容不同的条目。
        both_same: 两边都有且快速比对判定相同的相对路径列表。
        type_conflict: 两边同名但类型不同的相对路径列表。
    """

    only_in_a: list[str] = field(default_factory=list)
    only_in_b: list[str] = field(default_factory=list)
    both_diff: list[tuple[str, FileMetadata, FileMetadata]] = field(default_factory=list)
    both_same: list[str] = field(default_factory=list)
    type_conflict: list[str] = field(default_factory=list)


class Comparator:
    """文件比对工具类。

    提供快速比对、哈希比对和完整 diff 算法。
    """

    @staticmethod
    def quick_equal(a: FileMetadata, b: FileMetadata, mtime_tolerance: float = 2.0) -> bool:
        """快速判断两个文件元数据是否相同。

        Args:
            a: A 侧文件元数据。
            b: B 侧文件元数据。
            mtime_tolerance: mtime 容差（秒）。

        Returns:
            True 表示快速判定为相同。
        """
        if a.size != b.size:
            return False
        return abs(a.mtime - b.mtime) <= mtime_tolerance

    @staticmethod
    def hash_equal(a_path: Path, b_path: Path, algo: str = "blake2b") -> bool:
        """通过哈希比对两个文件内容是否完全相同。

        Args:
            a_path: A 侧文件绝对路径。
            b_path: B 侧文件绝对路径。
            algo: 哈希算法名。

        Returns:
            True 表示内容完全相同。

        Raises:
            FileNotFoundError: 任一文件不存在时。
            OSError: 读取失败时。
        """
        return Comparator._file_digest(a_path, algo) == Comparator._file_digest(b_path, algo)

    @staticmethod
    def diff(a_meta: dict[str, FileMetadata], b_meta: dict[str, FileMetadata]) -> DiffResult:
        """对比两侧扫描结果，输出五类差异。

        Args:
            a_meta: A 侧扫描结果。
            b_meta: B 侧扫描结果。

        Returns:
            DiffResult 实例。
        """
        result = DiffResult()
        for key in sorted(a_meta.keys() | b_meta.keys()):
            if key not in a_meta:
                result.only_in_b.append(key)
            elif key not in b_meta:
                result.only_in_a.append(key)
            else:
                Comparator._classify_common(key, a_meta[key], b_meta[key], result)
        return result

    @staticmethod
    def _file_digest(path: Path, algo: str) -> bytes:
        digest = hashlib.new(algo)
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(8192), b""):
                digest.update(chunk)
        return digest.digest()

    @staticmethod
    def _classify_common(
        key: str,
        a: FileMetadata,
        b: FileMetadata,
        result: DiffResult,
    ) -> None:
        if a.is_dir != b.is_dir:
            result.type_conflict.append(key)
        elif Comparator.quick_equal(a, b):
            result.both_same.append(key)
        else:
            result.both_diff.append((key, a, b))

"""tests/perf/conftest.py — 压力测试专用 fixture 和工具函数。"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Callable, Generator

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.config import Config  # noqa: E402
from src.manager import SyncManager  # noqa: E402
from src.state import SyncState  # noqa: E402

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 等待工具
# ---------------------------------------------------------------------------

def wait_until(
    predicate: Callable[[], bool],
    timeout: float = 120.0,
    interval: float = 1.0,
) -> bool:
    """轮询等待 predicate 为 True。

    Args:
        predicate: 返回 bool 的可调用对象。
        timeout: 超时秒数。
        interval: 轮询间隔秒数。

    Returns:
        True 表示在超时前满足条件，False 表示超时。
    """
    start = time.time()
    while time.time() - start < timeout:
        if predicate():
            return True
        time.sleep(interval)
    return False


# ---------------------------------------------------------------------------
# 文件生成工具
# ---------------------------------------------------------------------------

def generate_files(root: Path, count: int, size: int = 64) -> None:
    """批量生成测试文件（分子目录，避免单目录文件数过多）。

    Args:
        root: 生成文件的根目录。
        count: 文件总数。
        size: 每个文件大小（字节）。
    """
    dirs_count = max(count // 100, 1)
    root.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        sub = root / f"sub_{i % dirs_count:04d}"
        sub.mkdir(exist_ok=True)
        (sub / f"file_{i:06d}.bin").write_bytes(b"x" * size)
    logger.info("生成 %d 个文件完成，根目录：%s", count, root)


def write_file(path: Path, size_bytes: int, fill: bytes = b"A") -> None:
    """写入指定大小的文件（真实内容，非稀疏）。

    Args:
        path: 目标文件路径。
        size_bytes: 文件大小（字节）。
        fill: 填充字节。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    chunk = fill * min(size_bytes, 65536)
    written = 0
    with open(path, "wb") as f:
        while written < size_bytes:
            to_write = min(len(chunk), size_bytes - written)
            f.write(chunk[:to_write])
            written += to_write
    logger.info("写入文件 %s（%d 字节）", path, size_bytes)


def count_files(root: Path) -> int:
    """递归统计目录下的文件数（不含目录）。

    Args:
        root: 根目录。

    Returns:
        文件总数。
    """
    total = 0
    for _, _, files in os.walk(root):
        total += len(files)
    return total


# ---------------------------------------------------------------------------
# Fixture：SyncManager 工厂
# ---------------------------------------------------------------------------

@pytest.fixture
def make_manager(tmp_path: Path) -> Generator[SyncManager, None, None]:
    """创建并启动 SyncManager，测试结束后自动关闭。"""
    state_path = tmp_path / "state.json"
    state = SyncState(state_path)
    state.load()

    config = Config(tmp_path / "config.toml")
    mgr = SyncManager(config=config, state=state)
    mgr.start()

    yield mgr

    mgr.shutdown(timeout=15.0)

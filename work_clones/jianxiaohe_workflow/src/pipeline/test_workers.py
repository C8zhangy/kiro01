"""测试用 Worker 函数（模块级，可被 multiprocessing spawn 序列化）。"""
from __future__ import annotations

import multiprocessing
import os
import time
from pathlib import Path


def simple_worker(file_path: str, q: multiprocessing.Queue) -> None:
    """正常完成的 worker，发送 PROGRESS 事件。"""
    from src.pipeline.progress_bus import EventType, ProgressEvent
    q.put_nowait(ProgressEvent(EventType.PROGRESS, file_path, progress_pct=50))
    q.put_nowait(ProgressEvent(EventType.PROGRESS, file_path, progress_pct=100))


def failing_worker(file_path: str, q: multiprocessing.Queue) -> None:
    """b.xlsx 抛异常的 worker。"""
    from src.pipeline.progress_bus import EventType, ProgressEvent
    if "b.xlsx" in file_path:
        raise RuntimeError("模拟失败")
    q.put_nowait(ProgressEvent(EventType.PROGRESS, file_path, progress_pct=100))


def slow_worker(file_path: str, q: multiprocessing.Queue) -> None:
    """慢 worker，用于测试 cancel。"""
    time.sleep(10)


def write_tmp_worker(file_path: str, q: multiprocessing.Queue) -> None:
    """写半截 .tmp 文件后 sleep，用于测试 cancel 后清理。"""
    tmp = Path(file_path).parent / "test_cancel.tmp"
    tmp.write_text("partial")
    time.sleep(10)


def crash_worker(file_path: str, q: multiprocessing.Queue) -> None:
    """crash.xlsx 直接 os._exit(1) 模拟 segfault。"""
    from src.pipeline.progress_bus import EventType, ProgressEvent
    if "crash" in Path(file_path).name:
        os._exit(1)
    q.put_nowait(ProgressEvent(EventType.PROGRESS, file_path, progress_pct=100))

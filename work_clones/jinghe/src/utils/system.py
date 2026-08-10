"""src/utils/system.py — Windows IO 优先级与磁盘速度检测。"""

from __future__ import annotations

import os
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from src.logger import get_app_logger

_logger = get_app_logger(__name__)

# Windows SetPriorityClass 常量
PROCESS_MODE_BACKGROUND_BEGIN: int = 0x00100000
PROCESS_MODE_BACKGROUND_END: int = 0x00200000

# 慢盘判定阈值：单次 fsync 耗时超过此值（秒）视为慢盘
_SLOW_DISK_THRESHOLD_S: float = 0.05  # 50ms

# 慢盘检测缓存：key = 磁盘根路径字符串，value = (is_slow: bool, expire_time: float)
_slow_disk_cache: dict[str, tuple[bool, float]] = {}
_slow_disk_cache_lock = threading.Lock()


# ---------------------------------------------------------------------------
# IO 优先级 API
# ---------------------------------------------------------------------------

def set_low_priority_io() -> bool:
    """将当前进程设为后台 IO 优先级。

    Returns: True 设置成功，False 失败（非 Windows 或权限不足）。
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        result = ctypes.windll.kernel32.SetPriorityClass(
            handle, PROCESS_MODE_BACKGROUND_BEGIN
        )
        if result:
            _logger.debug("IO 优先级已降低（后台模式）")
        else:
            _logger.warning("SetPriorityClass(BEGIN) 返回 0，可能权限不足")
        return bool(result)
    except Exception as exc:
        _logger.warning("set_low_priority_io 失败：%s", exc)
        return False


def restore_normal_priority() -> bool:
    """恢复正常 IO 优先级。

    Returns: True 恢复成功。
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        result = ctypes.windll.kernel32.SetPriorityClass(
            handle, PROCESS_MODE_BACKGROUND_END
        )
        if result:
            _logger.debug("IO 优先级已恢复正常")
        else:
            _logger.warning("SetPriorityClass(END) 返回 0")
        return bool(result)
    except Exception as exc:
        _logger.warning("restore_normal_priority 失败：%s", exc)
        return False


@contextmanager
def low_priority_context() -> Iterator[None]:
    """with 块内降低 IO 优先级，退出时恢复（异常安全）。"""
    set_low_priority_io()
    try:
        yield
    finally:
        restore_normal_priority()


# ---------------------------------------------------------------------------
# 慢盘检测
# ---------------------------------------------------------------------------

def is_slow_disk(path: Path, cache_ttl: int = 300) -> bool:
    """判断目标路径所在磁盘是否为慢速（USB / 机械盘）。

    通过 1KB 文件写 + fsync 计时判定，结果缓存 cache_ttl 秒。

    Args:
        path: 目标路径（文件或目录均可）。
        cache_ttl: 缓存有效秒数，默认 300（5 分钟）。
    Returns: True 表示慢盘。
    """
    cache_key = _disk_root_key(path)
    now = time.monotonic()

    with _slow_disk_cache_lock:
        cached = _slow_disk_cache.get(cache_key)
        if cached is not None:
            is_slow, expire = cached
            if now < expire:
                return is_slow

    try:
        result = _measure_disk_speed(path)
    except Exception as exc:
        _logger.debug("is_slow_disk 检测异常，视为非慢盘：%s", exc)
        result = False

    with _slow_disk_cache_lock:
        _slow_disk_cache[cache_key] = (result, now + cache_ttl)

    _logger.debug("慢盘检测：%s → %s（缓存 %ds）", cache_key, result, cache_ttl)
    return result


def clear_slow_disk_cache() -> None:
    """清除慢盘检测缓存（主要供测试使用）。"""
    with _slow_disk_cache_lock:
        _slow_disk_cache.clear()


# ---------------------------------------------------------------------------
# 内部实现
# ---------------------------------------------------------------------------

def _disk_root_key(path: Path) -> str:
    """获取路径所在磁盘的根路径字符串（用作缓存 key）。"""
    try:
        resolved = path.resolve()
        # Windows: C:\, D:\  Unix: /
        return str(resolved.anchor)
    except Exception:
        return str(path)[:3]


def _measure_disk_speed(path: Path) -> bool:
    """执行 1KB 写 + fsync 测速，返回 True 表示慢盘。"""
    # 确定测试目录：若 path 是文件取其父目录，否则直接用
    try:
        test_dir = path.parent if path.suffix else path
        if not test_dir.exists():
            test_dir = path.resolve().anchor  # fallback 到根目录
            test_dir = Path(test_dir)
    except Exception:
        return False

    tmp_path = test_dir / f".镜合_disktest_{os.getpid()}.tmp"
    try:
        data = b"x" * 1024  # 1KB
        start = time.monotonic()
        with open(tmp_path, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        elapsed = time.monotonic() - start
        return elapsed > _SLOW_DISK_THRESHOLD_S
    except Exception as exc:
        _logger.debug("慢盘检测写测试失败（视为非慢盘）：%s", exc)
        return False
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass

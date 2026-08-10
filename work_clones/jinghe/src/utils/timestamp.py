"""Project-wide timestamp formatting and parsing helpers."""

from __future__ import annotations

from datetime import datetime

TS_FORMAT: str = "%Y-%m-%d %H:%M:%S"
TS_FORMAT_FILENAME: str = "%Y%m%d_%H%M%S"


def now_str() -> str:
    """返回当前本地时间的标准字符串。

    Returns:
        格式如 '2025-05-14 14:30:00' 的字符串。
    """
    return datetime.now().strftime(TS_FORMAT)


def from_epoch(t: float) -> str:
    """将 Unix 时间戳（秒）转换为标准格式字符串。

    Args:
        t: Unix 时间戳（float，秒）。

    Returns:
        标准格式时间字符串。

    Raises:
        ValueError: t 为负数时。
        OSError: t 超出平台支持范围时。
    """
    if t < 0:
        raise ValueError("时间戳不能为负数")
    return datetime.fromtimestamp(t).strftime(TS_FORMAT)


def filename_stamp() -> str:
    """返回适合用作文件名的时间戳。

    Returns:
        格式如 '20250514_143000' 的字符串。
    """
    return datetime.now().strftime(TS_FORMAT_FILENAME)


def parse_str(s: str) -> datetime:
    """解析标准格式时间字符串为 datetime 对象。

    Args:
        s: 格式为 'YYYY-MM-DD HH:MM:SS' 的字符串。

    Returns:
        对应的 datetime 对象（无时区信息）。

    Raises:
        ValueError: 格式不匹配时。
    """
    return datetime.strptime(s, TS_FORMAT)

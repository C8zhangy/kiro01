from __future__ import annotations

import sys
from pathlib import Path


def resource_path(relative: str) -> Path:
    """返回资源文件的绝对路径，兼容开发模式与 PyInstaller 打包模式。

    PyInstaller 单体 exe 运行时，资源解压至 sys._MEIPASS 临时目录；
    开发模式下，以项目根目录（src/ 的父目录）为基准。
    """
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / relative

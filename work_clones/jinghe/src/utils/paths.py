"""Path helpers for app data, logs, config, and Windows long paths."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME: str = "镜合"
LONG_PATH_PREFIX: str = "\\\\?\\"
UNC_LONG_PREFIX: str = "\\\\?\\UNC\\"


def to_long_path(p: str | Path) -> str:
    """将路径转换为支持 >260 字符的 \\\\?\\ 前缀形式。

    Args:
        p: 文件或目录路径。

    Returns:
        带长路径前缀的字符串。

    Raises:
        ValueError: 路径为空字符串时抛出。
    """
    path_text = os.fspath(p)
    if not path_text:
        raise ValueError("路径不能为空")
    if path_text.startswith(LONG_PATH_PREFIX):
        return path_text

    abs_path = os.path.abspath(path_text)
    if abs_path.startswith("\\\\"):
        return UNC_LONG_PREFIX + abs_path.lstrip("\\")
    return LONG_PATH_PREFIX + abs_path


def get_app_data_dir() -> Path:
    """返回 %APPDATA%\\镜合\\，不存在则创建。

    Returns:
        数据根目录 Path 对象（已确保存在）。
    """
    base_dir = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    app_dir = base_dir / APP_NAME
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


def get_config_path() -> Path:
    """返回配置文件路径 %APPDATA%\\镜合\\config\\app.toml。

    Returns:
        配置文件 Path 对象，且 config 目录已存在。
    """
    config_dir = get_app_data_dir() / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    return config_dir / "app.toml"


def get_log_dir() -> Path:
    """返回日志目录 %APPDATA%\\镜合\\logs\\，不存在则创建。

    Returns:
        日志目录 Path 对象（已确保存在）。
    """
    log_dir = get_app_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir


def get_state_path() -> Path:
    """返回同步状态文件路径 %APPDATA%\\镜合\\sync_state.json。

    Returns:
        状态文件 Path 对象。
    """
    return get_app_data_dir() / "sync_state.json"


def normalize_path(p: str | Path) -> Path:
    """统一路径形式：去 \\\\?\\ 前缀、转绝对路径、resolve 符号链接。

    Args:
        p: 任意路径。

    Returns:
        标准化后的绝对 Path 对象。
    """
    path_text = os.fspath(p)
    if path_text.startswith(UNC_LONG_PREFIX):
        path_text = "\\\\" + path_text[len(UNC_LONG_PREFIX) :]
    elif path_text.startswith(LONG_PATH_PREFIX):
        path_text = path_text[len(LONG_PATH_PREFIX) :]
    return Path(os.path.abspath(path_text)).resolve()


def get_resource_path(relative: str) -> Path:
    """获取打包后/开发时的资源文件路径。

    PyInstaller --onefile 模式下资源在 sys._MEIPASS 临时目录中。
    开发模式下在项目根目录（src/utils/paths.py 的 parents[2]）。

    Args:
        relative: 相对路径（如 'assets/icons/idle.ico'）。

    Returns:
        资源文件的绝对 Path。

    Raises:
        FileNotFoundError: 资源文件不存在时。
    """
    if getattr(sys, "frozen", False):
        # PyInstaller --onefile 解压临时目录
        base = Path(getattr(sys, "_MEIPASS"))
    else:
        # 开发模式：项目根目录（src/utils/paths.py → parents[2]）
        base = Path(__file__).resolve().parents[2]
    result = base / relative
    if not result.exists():
        raise FileNotFoundError(f"资源文件不存在：{result}")
    return result

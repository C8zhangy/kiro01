"""开机自启管理模块（注册表 HKCU\\Run）。"""

from __future__ import annotations

import sys
import winreg
from pathlib import Path

from src.logger import get_app_logger

APP_NAME: str = "镜合"
REG_PATH: str = r"Software\Microsoft\Windows\CurrentVersion\Run"

logger = get_app_logger(__name__)


def is_enabled() -> bool:
    """读注册表判断是否已设置开机自启。

    Returns:
        True 表示注册表中存在自启项。

    Raises:
        OSError: 注册表访问被系统拒绝时。
    """
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.exception("读取自启注册表失败：%s", exc)
        raise


def enable(exe_path: Path | None = None) -> bool:
    """写入注册表实现开机自启。

    Args:
        exe_path: 可执行文件路径，None 时自动检测。

    Returns:
        True 写入成功，False 开发模式跳过。

    Raises:
        OSError: 注册表写入被拒绝时。
    """
    if not is_frozen():
        logger.info("开发模式，跳过写入注册表")
        return False

    path = exe_path.resolve() if exe_path is not None else get_current_exe_path()
    command = f'"{path}" --silent'
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            REG_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
    except OSError as exc:
        logger.exception("写入自启注册表失败：%s", exc)
        raise

    logger.info("已启用开机自启：%s", command)
    return True


def disable() -> bool:
    """从注册表删除自启项。

    Returns:
        True 删除成功，False 项不存在。

    Raises:
        OSError: 注册表操作被拒绝时。
    """
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            REG_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, APP_NAME)
            return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.exception("删除自启注册表失败：%s", exc)
        raise


def get_current_exe_path() -> Path:
    """获取当前程序的真实可执行文件路径。

    Returns:
        PyInstaller 打包后为 exe 路径，开发模式为 python.exe 路径。
    """
    return Path(sys.executable).resolve()


def is_frozen() -> bool:
    """判断当前是否为 PyInstaller 打包环境。

    Returns:
        True 表示打包环境。
    """
    return bool(getattr(sys, "frozen", False))


def is_path_outdated() -> bool:
    """判断注册表中记录的路径是否与当前 exe 路径不一致。

    Returns:
        True 表示路径已过期（用户移动了 exe）。

    Raises:
        OSError: 注册表访问被拒绝时。
    """
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
            command, _value_type = winreg.QueryValueEx(key, APP_NAME)
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.exception("读取自启注册表路径失败：%s", exc)
        raise

    registered_path = _extract_exe_path(str(command))
    if not registered_path:
        return True

    return _normalize_path(registered_path) != _normalize_path(get_current_exe_path())


def _extract_exe_path(command: str) -> Path | None:
    if command.startswith('"'):
        end_index = command.find('"', 1)
        if end_index == -1:
            return None
        return Path(command[1:end_index])

    path_text = command.split(" --silent", 1)[0].strip()
    return Path(path_text) if path_text else None


def _normalize_path(path: Path) -> str:
    return str(path.resolve()).casefold()

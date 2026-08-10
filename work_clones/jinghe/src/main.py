"""Minimal application entry point."""

from __future__ import annotations

import argparse
import ctypes
import os
import signal
import sys
import traceback
from argparse import Namespace
from pathlib import Path

from src.config import Config
from src.gui.tray_app import TrayApp
from src.logger import get_app_logger, setup_logging
from src.manager import SyncManager
from src.single_instance import SingleInstance
from src.state import SyncState
from src.utils.paths import (
    get_app_data_dir,
    get_config_path,
    get_log_dir,
    get_resource_path,
    get_state_path,
)
from src.utils.timestamp import now_str

APP_VERSION: str = "0.1.0"


def _setup_dpi_awareness() -> None:
    """设置进程 DPI 感知级别，避免高分屏模糊。

    必须在任何 GUI 操作（tkinter.Tk()）前调用。
    仅 Windows 生效，其他平台静默跳过。
    Win7 无 SetProcessDpiAwareness 时 fallback 到 SetProcessDPIAware。
    """
    if sys.platform != "win32":
        return
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE_V2 = 2（Win10 1703+）
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        # Win7 / 旧版 Windows 无此 API，降级处理
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def parse_args(argv: list[str] | None = None) -> Namespace:
    """解析命令行参数。

    Args:
        argv: 参数列表，None 时使用 sys.argv[1:]。

    Returns:
        解析后的 Namespace 对象。
    """
    parser = argparse.ArgumentParser(prog="镜合")
    parser.add_argument(
        "--silent",
        action="store_true",
        help="静默模式（不输出到控制台，开机自启用）",
    )
    return parser.parse_args(argv)


def init_app(args: Namespace) -> Config:
    """初始化应用。

    Args:
        args: 解析后的命令行参数。

    Returns:
        加载好的 Config 实例。
    """
    get_app_data_dir()
    level = "INFO" if args.silent else "DEBUG"
    setup_logging(level, get_log_dir())
    config = Config(get_config_path())
    config.load()
    logger = get_app_logger(__name__)
    logger.info("镜合 启动 v%s | 启动时间 %s", APP_VERSION, now_str())
    return config


def shutdown(config: Config) -> None:
    """优雅退出。

    Args:
        config: 当前配置实例。
    """
    config.save()
    logger = get_app_logger(__name__)
    logger.info("镜合 退出 | 退出时间 %s", now_str())


def main(argv: list[str] | None = None) -> int:
    """程序主入口。

    Args:
        argv: 命令行参数列表。

    Returns:
        退出码（0=正常，1=异常）。
    """
    _setup_dpi_awareness()  # 必须在任何 GUI 操作前调用
    instance = SingleInstance()
    config: Config | None = None
    manager: SyncManager | None = None
    try:
        if not instance.acquire():
            _show_already_running_message()
            return 0

        args = parse_args(argv)
        config = init_app(args)
        signal.signal(signal.SIGINT, _handle_sigint)

        state = SyncState(get_state_path())
        state.load()
        manager = SyncManager(config, state)
        manager.start()
        manager.recover()

        icon_dir = get_resource_path("assets/icons")
        app = TrayApp(manager, config, icon_dir)
        app.run()
        return 0
    except SystemExit:
        raise
    except Exception:
        _write_crash_log(_safe_crash_log_dir())
        return 1
    finally:
        _shutdown_manager(manager)
        if config is not None:
            shutdown(config)
        instance.release()
        _force_exit()


def _handle_sigint(signum: int, frame: object) -> None:
    sys.exit(0)


def _show_already_running_message() -> None:
    """使用 Win32 MessageBox 提示用户已有实例运行。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.user32.MessageBoxW(
            0,
            "镜合已在运行中，请勿重复启动。\n如需退出，请右键托盘图标 → 退出。",
            "镜合",
            0x00000040,
        )
    except Exception:
        pass


def _shutdown_manager(manager: SyncManager | None) -> None:
    """关闭同步管理器，避免退出路径泄漏后台线程。"""
    if manager is None:
        return
    try:
        manager.shutdown(timeout=5.0)
    except Exception:
        get_app_logger(__name__).exception("关闭 SyncManager 失败")


def _force_exit() -> None:
    """强制终止进程，确保不被残留线程卡住。"""
    os._exit(0)


def _write_crash_log(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    crash_path = log_dir / "crash.log"
    with crash_path.open("a", encoding="utf-8") as f:
        f.write(f"{now_str()} | CRASH | 未处理异常\n")
        f.write(traceback.format_exc())
        f.write("\n")


def _safe_crash_log_dir() -> Path:
    try:
        return get_log_dir()
    except OSError:
        return Path("logs")


if __name__ == "__main__":
    sys.exit(main())

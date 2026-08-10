from __future__ import annotations

import io
import os
import sys
import time
import traceback
from pathlib import Path

STARTUP_LOG_NAME = "startup.log"


def main(startup_log_path: str | None = None) -> None:
    """应用入口：多开拦截 → 加载配置 → 初始化主窗口 → 启动 GUI 主循环。"""
    log_path = startup_log_path or _startup_log_path()
    _write_startup_log(log_path, "main进入")
    _write_startup_log(log_path, "import logging：开始")
    import logging

    _write_startup_log(log_path, "import logging：成功")
    _write_startup_log(log_path, "import bootstrap.config_loader.load_config：开始")
    from bootstrap.config_loader import load_config

    _write_startup_log(log_path, "import bootstrap.config_loader.load_config：成功")
    _write_startup_log(log_path, "import bootstrap.mutex_guard.ensure_single_instance：开始")
    from bootstrap.mutex_guard import ensure_single_instance

    _write_startup_log(log_path, "import bootstrap.mutex_guard.ensure_single_instance：成功")
    _write_startup_log(log_path, "mutex状态：开始获取")
    try:
        _guard = ensure_single_instance()
    except SystemExit as error:
        _write_startup_log(log_path, f"mutex状态：已有实例或主动退出 code={error.code}")
        raise
    _write_startup_log(log_path, f"mutex状态：获取成功 guard={type(_guard).__name__}")
    _write_startup_log(log_path, "config加载：开始")
    config = load_config()
    _write_startup_log(log_path, f"config加载：成功 app_name={config.app.app_name}")
    _write_startup_log(log_path, "logging配置：开始")
    logging.basicConfig(
        level=_logging_level(config.app.log_level),
        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    from bootstrap.logging_center import init_logging

    # 使用与 startup.log 相同的路径策略确保日志写入可见位置
    _effective_data_dir = config.app.data_dir
    if getattr(sys, "frozen", False):
        # frozen 模式下强制使用 exe 同级目录/data，避免路径解析歧义
        _effective_data_dir = Path(os.path.dirname(os.path.abspath(sys.executable))) / "data"
    _write_startup_log(log_path, f"日志data_dir={_effective_data_dir}")
    init_logging(data_dir=_effective_data_dir, log_level=config.app.log_level)
    _write_startup_log(log_path, "logging配置：成功")
    # 验证日志目录是否创建成功
    _log_dir = _effective_data_dir / "00 运行日志"
    _write_startup_log(log_path, f"日志目录={_log_dir} 存在={_log_dir.exists()}")
    logging.getLogger(__name__).info("应用就绪：%s", config.app.app_name)
    _write_startup_log(log_path, "应用就绪")
    _write_startup_log(log_path, "import tkinter：开始")
    import tkinter as tk

    _write_startup_log(log_path, "import tkinter：成功")
    _write_startup_log(log_path, "import src.ui.main_window.MainWindow：开始")
    from src.ui.main_window import MainWindow

    _write_startup_log(log_path, "import src.ui.main_window.MainWindow：成功")
    root = tk.Tk()
    _main_window = MainWindow(root)
    root.mainloop()
    _write_startup_log(log_path, "main退出")


def _logging_level(level_name: str) -> int:
    import logging

    level = getattr(logging, level_name.upper(), logging.INFO)
    if not isinstance(level, int):
        return logging.INFO
    return level


def _show_startup_error(error: BaseException) -> None:
    """显示启动期异常的完整 traceback。"""
    from tkinter import messagebox

    detail = _format_traceback(error)
    messagebox.showerror("监小盒启动失败", detail)


def _startup_log_path() -> str:
    executable_dir = os.path.dirname(os.path.abspath(sys.executable))
    return os.path.join(executable_dir, STARTUP_LOG_NAME)


def _format_traceback(error: BaseException) -> str:
    return "".join(traceback.format_exception(type(error), error, error.__traceback__))


def _timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


def _read_existing_log(log_path: str) -> str:
    if not os.path.exists(log_path):
        return ""
    with io.open(log_path, "r", encoding="utf-8") as file_obj:
        return file_obj.read()


def _write_startup_log(log_path: str, message: str, append: bool = True) -> None:
    log_dir = os.path.dirname(log_path)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
    existing = _read_existing_log(log_path) if append else ""
    if existing and not existing.endswith("\n"):
        existing = f"{existing}\n"
    tmp_path = f"{log_path}.tmp"
    with io.open(tmp_path, "w", encoding="utf-8", newline="\n") as file_obj:
        file_obj.write(existing)
        file_obj.write(f"{_timestamp()} | {message}\n")
    os.replace(tmp_path, log_path)


if __name__ == "__main__":
    # PyInstaller frozen exe 中 multiprocessing 子进程必须先调用 freeze_support
    import multiprocessing
    multiprocessing.freeze_support()

    _log_path = _startup_log_path()
    _write_startup_log(_log_path, "解释器启动", append=False)
    try:
        main(_log_path)
    except Exception as error:
        _write_startup_log(_log_path, f"异常traceback：\n{_format_traceback(error)}")
        try:
            _show_startup_error(error)
        except Exception as popup_error:
            _write_startup_log(
                _log_path,
                f"启动异常弹窗失败traceback：\n{_format_traceback(popup_error)}",
            )
        raise

"""Persistent hidden Tk root window running in a dedicated daemon thread.

All Tkinter dialogs must be scheduled via TkHost.schedule() to avoid
the Win32 DDE deadlock that occurs when tk.Tk() is created in a thread
while the main thread runs a PeekMessage loop.
"""

from __future__ import annotations

import threading
import tkinter as tk
from collections.abc import Callable

from src.logger import get_app_logger


class TkHost:
    """程序生命周期内唯一的 Tk 根窗口宿主。

    在独立 daemon 线程里运行 tk.Tk() + mainloop()。
    其他线程通过 schedule(fn) 将任务投递到该线程执行。
    """

    def __init__(self) -> None:
        self._root: tk.Tk | None = None
        self._ready = threading.Event()
        self._log = get_app_logger(__name__)
        self._thread = threading.Thread(
            target=self._run, name="TkHost", daemon=True
        )
        self._thread.start()
        # 等待 Tk 初始化完成（最多 5 秒）
        if not self._ready.wait(timeout=5.0):
            self._log.error("TkHost: tk.Tk() 初始化超时")

    def schedule(self, fn: Callable[[], None]) -> None:
        """从任意线程将 fn 投递到 Tk 线程执行。

        Args:
            fn: 要在 Tk 线程中执行的无参函数。
        """
        root = self._root
        if root is None:
            self._log.warning("TkHost.schedule: root 未就绪，丢弃任务")
            return
        try:
            root.after(0, fn)
        except tk.TclError as exc:
            self._log.warning("TkHost.schedule 失败: %s", exc)

    def stop(self) -> None:
        """销毁 Tk 根窗口，终止 mainloop。"""
        root = self._root
        if root is None:
            return
        try:
            root.after(0, root.destroy)
        except tk.TclError:
            pass

    def _run(self) -> None:
        try:
            self._root = tk.Tk()
            self._root.withdraw()
            self._ready.set()
            self._root.mainloop()
        except Exception:
            self._log.exception("TkHost GUI 线程异常")
        finally:
            self._root = None
            self._ready.set()  # 防止 wait 永久阻塞

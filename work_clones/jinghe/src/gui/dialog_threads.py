"""Helpers for running blocking Tk dialogs outside the tray message pump."""

from __future__ import annotations

import logging
import threading
import tkinter as tk
from collections.abc import Callable


def start_dialog_thread(
    name: str,
    target: Callable[[], None],
    log: logging.Logger,
    after: Callable[[], None] | None = None,
) -> None:
    """Run a blocking dialog target in a daemon thread and isolate failures."""

    def run() -> None:
        try:
            target()
        except Exception:
            log.exception("%s failed", name)
        finally:
            if after is not None:
                _safe_after(name, after, log)

    threading.Thread(target=run, name=name, daemon=True).start()


def _safe_after(name: str, after: Callable[[], None], log: logging.Logger) -> None:
    try:
        after()
    except Exception:
        log.exception("%s after callback failed", name)


def set_temporarily_topmost(window: object, log: logging.Logger, label: str) -> None:
    """Briefly mark a Tk window topmost so grab fallback windows are visible."""

    attributes = getattr(window, "attributes", None)
    if attributes is None:
        return
    try:
        attributes("-topmost", True)
        after = getattr(window, "after", None)
        if after is not None:
            after(200, lambda: attributes("-topmost", False))
    except tk.TclError:
        log.debug("%s topmost failed", label)


def bring_window_to_front(window: object, log: logging.Logger, label: str) -> None:
    """Deiconify, raise, and focus a Tk window while tolerating Tcl errors."""

    set_temporarily_topmost(window, log, label)
    for method_name in ("deiconify", "lift", "focus_force", "lift"):
        method = getattr(window, method_name, None)
        if method is None:
            continue
        try:
            method()
        except tk.TclError:
            log.debug("%s bring-to-front failed: %s", label, method_name)

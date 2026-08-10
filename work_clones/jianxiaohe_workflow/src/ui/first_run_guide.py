"""首次启动引导：app_meta 标记检查与模态弹窗。"""
from __future__ import annotations

import sqlite3
import tkinter as tk
from tkinter import ttk

_FIRST_RUN_KEY = "first_run_done"


def check_first_run(conn: sqlite3.Connection) -> bool:
    """检查是否首次启动（app_meta 无 first_run_done 记录）。"""
    row = conn.execute(
        "SELECT value FROM app_meta WHERE key = ?",
        (_FIRST_RUN_KEY,),
    ).fetchone()
    return row is None


def mark_first_run_done(conn: sqlite3.Connection) -> None:
    """写入 first_run_done=1 到 app_meta。"""
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
            (_FIRST_RUN_KEY, "1"),
        )


def show_guide_dialog(parent: tk.Widget, conn: sqlite3.Connection | None = None) -> None:
    """显示首次启动引导弹窗；传入 conn 时关闭后写入 first_run_done。"""
    dlg = tk.Toplevel(parent)
    dlg.title("首次启动引导")
    dlg.resizable(False, False)
    if parent.winfo_viewable():
        dlg.transient(parent)
    dlg.grab_set()

    ttk.Label(dlg, text="欢迎使用监小盒", font=("", 12, "bold")).pack(
        padx=18, pady=(16, 8)
    )
    ttk.Label(dlg, text=_guide_text(), justify=tk.LEFT).pack(
        padx=18, pady=(0, 12), anchor=tk.W
    )
    ttk.Button(dlg, text="我知道了", command=dlg.destroy).pack(pady=(0, 14))
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    dlg.wait_window()
    if conn is not None:
        mark_first_run_done(conn)


def _guide_text() -> str:
    return (
        "操作流程：\n"
        "1. 在“样本入库”导入历史人工标注文件，建立样本库。\n"
        "2. 在“分类打标”选择待处理 Excel 文件，执行自动打标。\n"
        "3. 处理完成后检查输出结果，必要时复核低置信度行。"
    )

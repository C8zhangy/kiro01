"""样本入库面板弹窗集合：预览、打标确认、冲突、覆盖确认。"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any


def show_preview_dialog(parent: tk.Widget, info: Any) -> bool:
    """导入预览弹窗（模态），确认返回 True。

    Args:
        parent: 父控件。
        info: 入库预览数据。

    Returns:
        用户确认返回 True，取消返回 False。
    """
    result = [False]
    dlg = _modal_dialog(parent, "入库预览")
    base = _add_preview_meta(dlg, info)
    btn_row = _add_preview_rows(dlg, info, base)
    _add_grid_bool_buttons(dlg, btn_row, result, "确认入库")
    dlg.wait_window()
    return result[0]


def show_classify_source_confirm(parent: tk.Widget) -> bool:
    """打标结果直接入库确认弹窗，确认返回 True。

    Args:
        parent: 父控件。

    Returns:
        用户确认返回 True，取消返回 False。
    """
    result = [False]
    dlg = _modal_dialog(parent, "确认入库")
    ttk.Label(
        dlg,
        text="检测到此文件为打标结果文件。\n确认将打标结果直接入库到样本库？",
        justify=tk.CENTER,
    ).pack(padx=16, pady=(16, 8))
    _add_pack_bool_buttons(dlg, result, "确认入库")
    dlg.wait_window()
    return result[0]


def show_conflict_dialog(parent: tk.Widget, conflicts: list[dict], attempt: int) -> str:
    """标签冲突弹窗。

    attempt=1 → 仅显示拒绝（返回 'reject'）。
    attempt=2 → 可选"跳过冲突行其余入库"（返回 'skip_conflict'）或取消（返回 'cancel'）。

    Args:
        parent: 父控件。
        conflicts: 冲突详情列表。
        attempt: 当前尝试次数。

    Returns:
        'reject' | 'skip_conflict' | 'cancel'
    """
    result = ["reject" if attempt == 1 else "cancel"]
    dlg = _modal_dialog(parent, "标签冲突")
    _add_conflict_body(dlg, conflicts)
    _add_conflict_buttons(dlg, result, attempt)
    dlg.wait_window()
    return result[0]


def show_overwrite_confirm(parent: tk.Widget, need_confirm: list[dict]) -> bool:
    """系统→人工覆盖二次确认弹窗，显示具体行数。确认返回 True。

    Args:
        parent: 父控件。
        need_confirm: 需要确认覆盖的行列表。

    Returns:
        用户确认返回 True，取消返回 False。
    """
    result = [False]
    dlg = _modal_dialog(parent, "覆盖确认")
    ttk.Label(dlg, text=_overwrite_text(need_confirm), justify=tk.CENTER).pack(
        padx=16, pady=(16, 8)
    )
    ttk.Label(dlg, text=_row_index_text(need_confirm), foreground="gray").pack(
        padx=16, pady=(0, 8)
    )
    _add_pack_bool_buttons(dlg, result, "确认覆盖")
    dlg.wait_window()
    return result[0]


def _modal_dialog(parent: tk.Widget, title: str) -> tk.Toplevel:
    dlg = tk.Toplevel(parent)
    dlg.title(title)
    dlg.resizable(False, False)
    dlg.grab_set()
    return dlg


def _add_preview_meta(dlg: tk.Toplevel, info: Any) -> int:
    rows = [
        ("文件", info.file_path.name),
        ("工作表", info.sheet_name),
        ("数据起始行", f"第 {info.data_start_row} 行"),
        ("数据总行数", f"{info.total_data_rows} 行"),
        ("户类", info.subject_kind),
    ]
    for row, (label, value) in enumerate(rows):
        ttk.Label(dlg, text=f"{label}：").grid(row=row, column=0, sticky=tk.E, padx=(8, 2), pady=2)
        ttk.Label(dlg, text=value).grid(row=row, column=1, sticky=tk.W, padx=(2, 8), pady=2)
    return len(rows)


def _add_preview_rows(dlg: tk.Toplevel, info: Any, base: int) -> int:
    ttk.Label(dlg, text="前 3 行预览：").grid(
        row=base, column=0, columnspan=2, sticky=tk.W, padx=8, pady=(6, 2)
    )
    for index, row_data in enumerate(info.first_3_rows[:3]):
        text = f"  第{index + 1}行: {'  |  '.join(row_data)}"
        ttk.Label(dlg, text=text, foreground="gray").grid(
            row=base + 1 + index, column=0, columnspan=2, sticky=tk.W, padx=16, pady=1
        )
    return base + 1 + min(len(info.first_3_rows), 3)


def _add_grid_bool_buttons(
    dlg: tk.Toplevel, row: int, result: list[bool], confirm_text: str
) -> None:
    def confirm() -> None:
        result[0] = True
        dlg.destroy()

    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    ttk.Button(dlg, text=confirm_text, command=confirm).grid(
        row=row, column=0, padx=8, pady=8, sticky=tk.E
    )
    ttk.Button(dlg, text="取消", command=dlg.destroy).grid(
        row=row, column=1, padx=8, pady=8, sticky=tk.W
    )


def _add_pack_bool_buttons(dlg: tk.Toplevel, result: list[bool], confirm_text: str) -> None:
    frame = ttk.Frame(dlg)
    frame.pack(pady=(0, 12))

    def confirm() -> None:
        result[0] = True
        dlg.destroy()

    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    ttk.Button(frame, text=confirm_text, command=confirm).pack(side=tk.LEFT, padx=8)
    ttk.Button(frame, text="取消", command=dlg.destroy).pack(side=tk.LEFT, padx=8)


def _add_conflict_body(dlg: tk.Toplevel, conflicts: list[dict]) -> None:
    ttk.Label(dlg, text=f"发现 {len(conflicts)} 处标签冲突：").pack(
        anchor=tk.W, padx=12, pady=(12, 4)
    )
    for conflict in conflicts[:5]:
        ttk.Label(dlg, text=_conflict_text(conflict), foreground="red").pack(
            anchor=tk.W, padx=20, pady=1
        )
    if len(conflicts) > 5:
        ttk.Label(dlg, text=f"  ...共 {len(conflicts)} 处", foreground="gray").pack(
            anchor=tk.W, padx=20
        )


def _add_conflict_buttons(dlg: tk.Toplevel, result: list[str], attempt: int) -> None:
    frame = ttk.Frame(dlg)
    frame.pack(pady=(8, 12))

    def finish(action: str) -> None:
        result[0] = action
        dlg.destroy()

    dlg.protocol("WM_DELETE_WINDOW", lambda: finish("cancel"))
    if attempt == 1:
        ttk.Label(dlg, text="请修正冲突后重新导入。", foreground="gray").pack(
            padx=12, pady=(0, 4)
        )
        ttk.Button(frame, text="拒绝入库", command=lambda: finish("reject")).pack(
            side=tk.LEFT, padx=8
        )
        return
    ttk.Button(frame, text="跳过冲突行其余入库", command=lambda: finish("skip_conflict")).pack(
        side=tk.LEFT, padx=8
    )
    ttk.Button(frame, text="取消", command=lambda: finish("cancel")).pack(side=tk.LEFT, padx=8)


def _conflict_text(conflict: dict) -> str:
    label_type = conflict.get("label_type", "?")
    label_info = conflict.get("label_info", "?")
    existing = conflict.get("existing_label_info", "?")
    return f"  行 {conflict['row_index']}：{label_type} → {label_info}（已有：{existing}）"


def _overwrite_text(need_confirm: list[dict]) -> str:
    return f"以下 {len(need_confirm)} 行将以系统标注覆盖人工标注：\n确认后不可撤销，请谨慎操作。"


def _row_index_text(need_confirm: list[dict]) -> str:
    row_indices = [str(row["row_index"]) for row in need_confirm[:10]]
    if len(need_confirm) > 10:
        row_indices.append(f"...共 {len(need_confirm)} 行")
    return "行号：" + "、".join(row_indices)

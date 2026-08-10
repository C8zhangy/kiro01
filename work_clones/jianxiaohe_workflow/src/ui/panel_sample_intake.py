"""样本入库面板：文件选择、预览确认、冲突处理、覆盖确认、入库小结。"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox
from tkinter import ttk
import tkinter as tk
from typing import TYPE_CHECKING, Any

from . import intake_dialogs as _dlg
from . import sample_intake_loader as _loader

if TYPE_CHECKING:
    from src.ui.main_window import MainWindow

logger = logging.getLogger(__name__)

__all__ = ["PanelSampleIntake", "IntakePreviewInfo", "IntakeSummary"]

# 重新导出供测试 monkeypatch
prepare_intake_file = _loader.prepare_intake_file
detect_overwrite_need_confirm = _loader.detect_overwrite_need_confirm


@dataclass(frozen=True)
class IntakePreviewInfo:
    """入库预览数据。"""

    file_path: Path
    sheet_name: str
    data_start_row: int
    total_data_rows: int
    first_3_rows: list[list[str]]
    subject_kind: str
    is_from_classify: bool


@dataclass(frozen=True)
class IntakeSummary:
    """入库完成小结。"""

    inserted: int
    skipped: int
    conflict: int


class PanelSampleIntake:
    """样本入库面板，挂载于 MainWindow.tab_intake。"""

    def __init__(self, parent: ttk.Frame, main_window: "MainWindow") -> None:
        """初始化面板布局与状态。"""
        self._parent = parent
        self._mw = main_window
        self._selected_files: list[Path] = []
        self._conflict_attempt: int = 0
        self._build_ui()
        self._try_init_guidance()

    def _build_ui(self) -> None:
        self._guidance_var = tk.StringVar(value="")
        self._guidance_label = ttk.Label(
            self._parent, textvariable=self._guidance_var, foreground="blue"
        )
        self._guidance_label.pack(fill=tk.X, padx=8, pady=(6, 0))

        self._file_frame = ttk.LabelFrame(self._parent, text="文件选择")
        self._file_frame.pack(fill=tk.X, padx=8, pady=(6, 4))
        self._file_list_var = tk.StringVar(value="（未选择文件）")
        ttk.Label(self._file_frame, textvariable=self._file_list_var, wraplength=600).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=4, pady=4
        )
        ttk.Button(self._file_frame, text="选择文件", command=self.on_select_files).pack(
            side=tk.RIGHT, padx=4, pady=4
        )

        btn_frame = ttk.Frame(self._parent)
        btn_frame.pack(fill=tk.X, padx=8, pady=4)
        self._btn_start = ttk.Button(btn_frame, text="开始入库", command=self.on_start_intake)
        self._btn_start.pack(side=tk.LEFT, padx=(0, 4))

        self._summary_var = tk.StringVar(value="")
        ttk.Label(self._parent, textvariable=self._summary_var).pack(
            fill=tk.X, padx=8, pady=(4, 8)
        )

    def _try_init_guidance(self) -> None:
        try:
            conn = self._open_default_connection()
            try:
                self.check_empty_guidance(conn)
            finally:
                conn.close()
        except Exception:
            logger.debug("初始化引导检查跳过（数据库未就绪）", exc_info=True)

    def _open_default_connection(self) -> sqlite3.Connection:
        _loader.ensure_src_path()
        from src.bootstrap.config_loader import load_config
        from src.bootstrap.sqlite_schema import init_database

        cfg = load_config()
        return init_database(cfg.app.data_dir / "jianxiaohe.db")

    def check_empty_guidance(self, conn: sqlite3.Connection) -> None:
        """检查 samples 表是否为空，为空时显示首次使用引导提示。"""
        try:
            row = conn.execute("SELECT COUNT(*) FROM samples").fetchone()
        except Exception:
            logger.exception("check_empty_guidance 查询失败")
            return
        if (row[0] if row else 0) == 0:
            self._show_guidance("提示：samples 表为空，建议先导入历史已人工标注文件以建立样本库。")
            logger.info("samples 表为空，显示首次使用引导")
            return
        self._guidance_var.set("")
        self._guidance_label.pack_forget()

    def on_select_files(self) -> None:
        """文件选择按钮回调，限定 .xlsx。"""
        paths = filedialog.askopenfilenames(
            title="选择 Excel 文件（已标注）",
            filetypes=[("Excel 文件", "*.xlsx"), ("所有文件", "*.*")],
        )
        if not paths:
            return
        valid = [Path(path) for path in paths if Path(path).suffix.lower() == ".xlsx"]
        if len(valid) != len(paths):
            messagebox.showwarning("格式错误", f"已忽略 {len(paths) - len(valid)} 个非 .xlsx 文件")
        if not valid:
            return
        self._conflict_attempt = 0
        self._selected_files = valid
        names = "、".join(path.name for path in valid)
        self._file_list_var.set(f"已选 {len(valid)} 个文件：{names}")
        logger.info("已选文件: %s", names)

    def on_start_intake(self) -> None:
        """开始入库按钮回调，触发预览→确认→入库流程。"""
        if not self._selected_files:
            messagebox.showwarning("提示", "请先选择文件")
            return
        try:
            conn = self._open_default_connection()
        except Exception:
            logger.exception("打开数据库连接失败")
            messagebox.showerror("错误", "无法连接数据库")
            return
        try:
            self._run_selected_files(conn)
        except Exception:
            logger.exception("入库流程异常")
            self._mw.append_log("[入库] - 失败：处理异常，详情见运行日志")
            messagebox.showerror("入库失败", "处理过程发生异常，详情请查看运行日志。")
        finally:
            conn.close()

    def show_preview_dialog(self, info: IntakePreviewInfo) -> bool:
        """导入预览弹窗（模态），确认返回 True。"""
        return _dlg.show_preview_dialog(self._parent, info)

    def show_classify_source_confirm(self) -> bool:
        """打标结果直接入库确认弹窗，确认返回 True。"""
        return _dlg.show_classify_source_confirm(self._parent)

    def show_conflict_dialog(self, conflicts: list[dict], attempt: int) -> str:
        """标签冲突弹窗。

        attempt=1 → 仅显示拒绝（返回 'reject'）。
        attempt=2 → 可选"跳过冲突行其余入库"（返回 'skip_conflict'）或取消（返回 'cancel'）。
        """
        return _dlg.show_conflict_dialog(self._parent, conflicts, attempt)

    def show_overwrite_confirm(self, need_confirm: list[dict]) -> bool:
        """系统→人工覆盖二次确认弹窗，显示具体行数。确认返回 True。"""
        return _dlg.show_overwrite_confirm(self._parent, need_confirm)

    def show_summary(self, summary: IntakeSummary) -> None:
        """显示入库完成小结。"""
        text = (
            f"入库 {summary.inserted} 行 / "
            f"跳过 {summary.skipped} 行 / "
            f"冲突 {summary.conflict} 行"
        )
        self._summary_var.set(text)
        self._mw.append_log(f"[入库] - 完成：{text}")
        logger.info("入库小结: %s", text)

    def _show_guidance(self, text: str) -> None:
        if not self._guidance_label.winfo_manager():
            self._guidance_label.pack(
                fill=tk.X, padx=8, pady=(6, 0), before=self._file_frame
            )
        self._guidance_var.set(text)

    def _run_selected_files(self, conn: sqlite3.Connection) -> None:
        total = len(self._selected_files)
        self._mw.reset_progress()
        self._mw.append_log("[入库] - 开始入库流程")
        for index, file_path in enumerate(self._selected_files, start=1):
            self._mw.set_file_progress(index, total)
            self._mw.append_log(f"[入库] - 处理文件 {file_path.name}")
            summary = self._process_file(conn, file_path)
            if summary is not None:
                self.show_summary(summary)
        self._mw.append_log("[入库] - 所有文件处理完毕")

    def _process_file(
        self, conn: sqlite3.Connection, file_path: Path
    ) -> IntakeSummary | None:
        _loader.ensure_src_path()
        logger.info("入库文件处理开始: %s", file_path.name)
        self._mw.append_log(f"[入库] - 读取文件 {file_path.name}")
        data = prepare_intake_file(conn, file_path)
        if data is None:
            messagebox.showerror("读取失败", f"无法读取文件：{file_path.name}")
            return None
        logger.info(
            "入库文件准备完成: %s sheet=%s rows=%d",
            file_path.name,
            data.sheet_name,
            data.total_data_rows,
        )
        if not self._confirm_file(data, file_path):
            return None
        logger.info("加载入库引擎: %s", file_path.name)
        from src.dedup.dedup_engine import detect_label_conflict, ingest_samples

        conflicts = detect_label_conflict(conn, data.rows)
        if not self._resolve_conflicts(conflicts, file_path):
            return None
        force_overwrite = self._confirm_overwrite(conn, data.rows)
        if force_overwrite is None:
            return None
        result = ingest_samples(
            conn,
            data.rows,
            source_file=str(file_path),
            task_type="intake",
            force_overwrite_human=force_overwrite,
        )
        self._log_ingest_result(file_path, result)
        return self._summary_from_result(result)

    def _confirm_file(self, data: Any, file_path: Path) -> bool:
        preview = IntakePreviewInfo(
            file_path=data.file_path,
            sheet_name=data.sheet_name,
            data_start_row=data.data_start_row,
            total_data_rows=data.total_data_rows,
            first_3_rows=data.first_3_rows,
            subject_kind=data.subject_kind,
            is_from_classify=data.is_from_classify,
        )
        if not self.show_preview_dialog(preview):
            self._mw.append_log(f"[入库] - 已取消：{file_path.name}")
            return False
        if data.is_from_classify and not self.show_classify_source_confirm():
            self._mw.append_log(f"[入库] - 打标结果入库已取消：{file_path.name}")
            return False
        return True

    def _resolve_conflicts(self, conflicts: list[dict], file_path: Path) -> bool:
        if not conflicts:
            self._conflict_attempt = 0
            return True
        attempt = 2 if self._conflict_attempt >= 1 else 1
        action = self.show_conflict_dialog(conflicts, attempt)
        if action == "skip_conflict":
            self._conflict_attempt = 0
            return True
        if action == "reject":
            self._conflict_attempt = attempt
            self._mw.append_log(f"[入库] - 冲突拒绝：{file_path.name}")
            return False
        self._conflict_attempt = 0
        return False

    def _confirm_overwrite(self, conn: sqlite3.Connection, rows: list) -> bool | None:
        need_confirm = detect_overwrite_need_confirm(conn, rows)
        if not need_confirm:
            return False
        if not self.show_overwrite_confirm(need_confirm):
            return None
        return True

    def _log_ingest_result(self, file_path: Path, result: Any) -> None:
        self._mw.append_log(
            f"[入库] - 完成：{file_path.name} "
            f"inserted={result.inserted} overwritten={result.overwritten} "
            f"skipped={result.skipped_conflict}"
        )
        logger.info("文件入库完成: %s", file_path.name)

    def _summary_from_result(self, result: Any) -> IntakeSummary:
        return IntakeSummary(
            inserted=result.inserted + result.overwritten,
            skipped=result.skipped_conflict,
            conflict=result.skipped_conflict,
        )

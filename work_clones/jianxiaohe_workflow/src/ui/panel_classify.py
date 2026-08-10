"""分类打标面板：文件选择、预览弹窗、开始/取消、完成小结、打开结果。"""
from __future__ import annotations

import logging
import os
import queue
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox
from tkinter import ttk
import tkinter as tk
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.ui.main_window import MainWindow

logger = logging.getLogger(__name__)
_RESULT_PREFIX = "RESULT_PATH="
_SUMMARY_PREFIX = "SUMMARY="


@dataclass
class PreviewInfo:
    """导入预览弹窗数据。"""

    file_path: Path
    sheet_name: str
    data_start_row: int
    first_3_rows: list[list[str]]
    subject_kind: str


@dataclass
class TaskSummary:
    """任务完成小结。"""

    total_rows: int
    retrieval_hits: int
    pending_review: int


class PanelClassify:
    """分类打标面板。"""

    def __init__(self, parent: ttk.Frame, main_window: "MainWindow") -> None:
        """初始化分类打标面板布局。"""
        self._parent = parent
        self._mw = main_window
        self._selected_files: list[Path] = []
        self._result_path: Path | None = None
        self._progress_bus: Any | None = None
        self._orchestrator: Any | None = None
        self._running = False
        self._file_total = 0
        self._file_done = 0
        self._summary_total = 0
        self._summary_labeled = 0
        self._summary_blank = 0
        self._build_ui()

    def _build_ui(self) -> None:
        file_frame = ttk.LabelFrame(self._parent, text="文件选择")
        file_frame.pack(fill=tk.X, padx=8, pady=(8, 4))
        self._file_list_var = tk.StringVar(value="（未选择文件）")
        ttk.Label(file_frame, textvariable=self._file_list_var, wraplength=600).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=4, pady=4
        )
        ttk.Button(file_frame, text="选择文件", command=self.on_select_files).pack(
            side=tk.RIGHT, padx=4, pady=4
        )
        btn_frame = ttk.Frame(self._parent)
        btn_frame.pack(fill=tk.X, padx=8, pady=4)
        self._btn_start = ttk.Button(btn_frame, text="开始打标", command=self.on_start)
        self._btn_start.pack(side=tk.LEFT, padx=(0, 4))
        self._btn_cancel = ttk.Button(
            btn_frame, text="取消", command=self.on_cancel, state=tk.DISABLED
        )
        self._btn_cancel.pack(side=tk.LEFT, padx=(0, 4))
        self._btn_open = ttk.Button(
            btn_frame, text="打开结果文件", command=self.on_open_result, state=tk.DISABLED
        )
        self._btn_open.pack(side=tk.LEFT)
        self._summary_var = tk.StringVar(value="")
        ttk.Label(self._parent, textvariable=self._summary_var).pack(
            fill=tk.X, padx=8, pady=(4, 8)
        )

    def on_select_files(self) -> None:
        """文件选择回调（多文件）。"""
        paths = filedialog.askopenfilenames(
            title="选择 Excel 文件",
            filetypes=[("Excel 文件", "*.xlsx"), ("所有文件", "*.*")],
        )
        if not paths:
            logger.debug("文件选择已取消")
            return
        self._selected_files = [Path(p) for p in paths]
        names = "、".join(p.name for p in self._selected_files)
        self._file_list_var.set(f"已选 {len(self._selected_files)} 个文件：{names}")
        logger.info("已选文件: %s", names)

    def show_preview_dialog(self, info: PreviewInfo) -> bool:
        """显示导入预览弹窗，用户确认返回 True，取消返回 False。"""
        rows = ["  |  ".join(row) for row in info.first_3_rows[:3]]
        message = (
            f"文件：{info.file_path.name}\n目标工作表：{info.sheet_name}\n"
            f"数据起始行：第 {info.data_start_row} 行\n户类：{info.subject_kind}\n"
            f"前 3 行数据预览：\n" + "\n".join(rows)
        )
        return messagebox.askokcancel("导入预览", message, parent=self._parent)

    def on_start(self) -> None:
        """开始打标按钮回调。"""
        if not self._selected_files:
            messagebox.showwarning("提示", "请先选择文件")
            return
        if self._running:
            messagebox.showwarning("提示", "当前打标任务正在运行")
            return
        try:
            conn = self._open_default_connection()
            conn.close()
            self._begin_run()
            assert self._orchestrator is not None
            self._orchestrator.submit_batch(
                [str(p) for p in self._selected_files],
                classify_worker,
                output_dir=str(_default_base_dir() / "03 打标分类"),
            )
            self._mw.append_log("[打标] - 已提交后台任务")
            self._poll_progress()
        except Exception as exc:
            self._reset_run_state()
            logger.exception("启动分类打标失败")
            messagebox.showerror("错误", f"启动分类打标失败：{exc}")

    def on_cancel(self) -> None:
        """取消按钮回调。"""
        if self._orchestrator is not None and self._orchestrator.is_running():
            self._orchestrator.cancel()
        self._running = False
        self._btn_start.configure(state=tk.NORMAL)
        self._btn_cancel.configure(state=tk.DISABLED)
        self._mw.append_log("[打标] - 已取消")
        logger.info("打标已取消")

    def show_summary(self, summary: TaskSummary) -> None:
        """显示任务完成小结。"""
        text = (
            f"{summary.total_rows} 行 | "
            f"检索命中 {summary.retrieval_hits} | "
            f"待复核 {summary.pending_review}"
        )
        self._summary_var.set(text)
        self._running = False
        self._btn_start.configure(state=tk.NORMAL)
        self._btn_cancel.configure(state=tk.DISABLED)
        if self._result_path is not None:
            self._btn_open.configure(state=tk.NORMAL)
        logger.info("任务完成小结: %s", text)

    def on_open_result(self) -> None:
        """打开结果文件按钮回调。"""
        if self._result_path is None or not self._result_path.exists():
            messagebox.showwarning("提示", "结果文件不存在")
            return
        try:
            os.startfile(str(self._result_path))  # type: ignore[attr-defined]
        except AttributeError:
            subprocess.Popen(["xdg-open", str(self._result_path)])
        logger.info("打开结果文件: %s", self._result_path)

    def _open_default_connection(self) -> sqlite3.Connection:
        _ensure_src_path()
        from src.bootstrap.sqlite_schema import init_database

        return init_database(_default_base_dir() / "jianxiaohe.db")

    def _begin_run(self) -> None:
        _ensure_src_path()
        from src.pipeline.progress_bus import ProgressBus
        from src.pipeline.task_orchestrator import TaskOrchestrator

        self._progress_bus = ProgressBus()
        self._orchestrator = TaskOrchestrator(
            self._progress_bus, str(_default_base_dir() / "jianxiaohe.db")
        )
        self._running = True
        self._file_total = len(self._selected_files)
        self._file_done = self._summary_total = self._summary_labeled = self._summary_blank = 0
        self._result_path = None
        self._summary_var.set("")
        self._btn_start.configure(state=tk.DISABLED)
        self._btn_cancel.configure(state=tk.NORMAL)
        self._btn_open.configure(state=tk.DISABLED)
        self._mw.reset_progress()

    def _poll_progress(self) -> None:
        bus = self._progress_bus
        if bus is None:
            return
        for event in bus.poll(max_events=100):
            self._handle_progress_event(event)
        if not self._running:
            return
        if self._orchestrator is not None and self._orchestrator.is_running():
            self._parent.after(100, self._poll_progress)
            return
        for event in bus.poll(max_events=200):
            self._handle_progress_event(event)
        if self._running:
            self._finish_batch()

    def _handle_progress_event(self, event: Any) -> None:
        name = getattr(event.event_type, "value", str(event.event_type))
        file_name = Path(event.file_path).name if event.file_path else ""
        if name == "file_start":
            self._mw.set_file_progress(self._file_done + 1, self._file_total)
            self._mw.set_row_progress(0)
            self._mw.append_log(f"[{file_name}] - 开始处理")
        elif name == "progress":
            self._mw.set_row_progress(event.progress_pct)
            self._handle_worker_message(file_name, event.message)
        elif name == "file_done":
            self._file_done += 1
            self._mw.set_file_progress(self._file_done, self._file_total)
            self._mw.append_log(f"[{file_name}] - 处理完成")
        elif name == "file_failed":
            self._file_done += 1
            self._mw.set_file_progress(self._file_done, self._file_total)
            self._mw.append_log(f"[{file_name}] - 失败：{event.error}")
        elif name == "batch_done":
            self._finish_batch()
        elif name == "cancelled":
            self._finish_cancelled()

    def _handle_worker_message(self, file_name: str, message: str) -> None:
        if not message:
            return
        if message.startswith(_RESULT_PREFIX):
            self._result_path = Path(message[len(_RESULT_PREFIX):])
            self._mw.append_log(f"[{file_name}] - 结果文件：{self._result_path.name}")
            return
        if message.startswith(_SUMMARY_PREFIX):
            self._merge_summary(message[len(_SUMMARY_PREFIX):])
            return
        self._mw.append_log(f"[{file_name}] - {message}")

    def _merge_summary(self, payload: str) -> None:
        try:
            parts = dict(item.split("=", 1) for item in payload.split(";") if "=" in item)
            self._summary_total += int(parts.get("total", "0"))
            self._summary_labeled += int(parts.get("labeled", "0"))
            self._summary_blank += int(parts.get("blank", "0"))
        except ValueError:
            logger.warning("忽略无法解析的打标小结：%s", payload)

    def _finish_batch(self) -> None:
        if self._running:
            self.show_summary(TaskSummary(self._summary_total, self._summary_labeled, self._summary_blank))
            self._mw.append_log("[打标] - 所有文件处理完毕")

    def _finish_cancelled(self) -> None:
        self._running = False
        self._btn_start.configure(state=tk.NORMAL)
        self._btn_cancel.configure(state=tk.DISABLED)
        self._mw.append_log("[打标] - 已中止")

    def _reset_run_state(self) -> None:
        self._running = False
        self._btn_start.configure(state=tk.NORMAL)
        self._btn_cancel.configure(state=tk.DISABLED)
        self._btn_open.configure(state=tk.DISABLED)


def classify_worker(file_path: str, q: Any) -> None:
    """执行单个 Excel 分类打标任务，供 TaskOrchestrator 子进程调用。"""
    _ensure_src_path()
    from src.bootstrap.sqlite_schema import init_database
    from src.decision._task_history_helpers import create_classify_task

    path = Path(file_path)
    base_dir = _default_base_dir()
    _ensure_sidecar_dirs(base_dir)
    db_file = base_dir / "jianxiaohe.db"
    logger.info("classify_worker: base_dir=%s, db=%s, exists=%s", base_dir, db_file, db_file.exists())
    conn = init_database(db_file)
    # 诊断：子进程中直接写文件确认 samples 计数
    _diag_path = base_dir / "03 打标分类" / "_diag_cold_start.txt"
    try:
        _samples_count = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        _diag_path.write_text(
            f"db={db_file}\nexists={db_file.exists()}\nsamples={_samples_count}\n"
            f"frozen={getattr(sys, 'frozen', False)}\nexe={sys.executable}\n",
            encoding="utf-8",
        )
    except Exception:
        pass
    try:
        _emit(q, path, 0, "读取文件")
        data = _prepare_classify_data(conn, path)
        _emit(q, path, 10, f"识别完成：{data['sheet_name']}，{len(data['rows'])} 行")
        task_id = create_classify_task(conn, str(path))
        conn.commit()
        decisions, summary = _run_pipeline(conn, data, str(task_id), base_dir / "jianxiaohe.db", q)
        _emit(q, path, 92, "写入边车xlsx")
        result = _write_sidecar(path, data, decisions, base_dir)
        conn.commit()
        _emit(q, path, 100, _summary_message(summary))
        _emit(q, path, 100, f"{_RESULT_PREFIX}{result.output_path}")
    except Exception:
        conn.rollback()
        logger.exception("分类打标 worker 失败: %s", path)
        raise
    finally:
        conn.close()


def _ensure_src_path() -> None:
    if getattr(sys, "frozen", False):
        # frozen exe 模式：_MEIPASS 已包含所有模块，无需额外添加路径
        return
    root_dir = Path(__file__).resolve().parents[2]
    for path in (root_dir, root_dir / "src"):
        text = str(path)
        if text not in sys.path:
            sys.path.insert(0, text)


def _default_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        # frozen exe 模式：data 目录在 exe 同级
        return Path(os.path.dirname(os.path.abspath(sys.executable))) / "data"
    _ensure_src_path()
    from src.bootstrap.config_loader import load_config
    return load_config().app.data_dir


def _ensure_sidecar_dirs(base_dir: Path) -> None:
    (base_dir / "02 原始文件").mkdir(parents=True, exist_ok=True)
    (base_dir / "03 打标分类").mkdir(parents=True, exist_ok=True)


def _emit(q: Any, file_path: Path, pct: int, message: str) -> None:
    from src.pipeline.progress_bus import EventType, ProgressEvent

    try:
        q.put_nowait(ProgressEvent(EventType.PROGRESS, str(file_path), pct, message))
    except queue.Full:
        logger.warning("进度队列已满，丢弃事件：%s %s", file_path, message)


def _prepare_classify_data(conn: sqlite3.Connection, path: Path) -> dict[str, Any]:
    from src.io_layer.column_identifier import identify_columns
    from src.io_layer.excel_reader import read_excel
    from src.io_layer.sheet_identifier import IdentifyMode, identify_target_sheet

    excel = read_excel(path)
    try:
        sheet_info = identify_target_sheet(excel.workbook, IdentifyMode.CLASSIFY)
        sheet = excel.workbook[sheet_info.sheet_name]
        column_result = identify_columns(sheet, sheet_info.header_row, conn)
        role_cols = _role_columns(column_result)
        rows, row_numbers, first_3 = _read_rows(sheet, sheet_info.data_start_row, role_cols)
        subject_label, subject_kind = _subject_kind(rows, excel.extracted_name, path)
        return {
            "sheet_name": sheet_info.sheet_name,
            "header_row": sheet_info.header_row,
            "data_start_row": sheet_info.data_start_row,
            "first_3_rows": first_3,
            "subject_label": subject_label,
            "subject_kind": subject_kind,
            "account_no": _first_value(rows, "counterparty_account"),
            "rows": rows,
            "row_numbers": row_numbers,
            "col_map": _col_map(role_cols),
            "col_type_idx": role_cols["transaction_type"] + 1,
            "col_info_idx": role_cols["transaction_info"] + 1,
        }
    finally:
        excel.workbook.close()


def _role_columns(column_result: Any) -> dict[str, int]:
    matches = tuple(column_result.matches) + tuple(column_result.needs_confirm)
    return {match.role.value: match.col_index for match in matches}


def _col_map(role_cols: dict[str, int]) -> dict[str, str]:
    role_keys = {
        "transaction_type": "label_type", "transaction_info": "label_info",
        "counterparty": "counterparty_name", "account_no": "counterparty_account",
        "serial_no": "bank_serial_no", "date": "date", "income": "income",
        "expense": "expense", "balance": "balance", "bank": "bank", "name_aux": "name_aux",
    }
    result = {key: key for role, key in role_keys.items() if role in role_cols}
    result["amount"] = "amount"
    return result


def _read_rows(sheet: Any, start_row: int, role_cols: dict[str, int]) -> tuple[list[dict[str, str]], list[int], list[list[str]]]:
    rows: list[dict[str, str]] = []
    row_numbers: list[int] = []
    first_3: list[list[str]] = []
    for row_index, values in enumerate(sheet.iter_rows(min_row=start_row, values_only=True), start=start_row):
        value_tuple = tuple(values)
        if not any(_cell_text(value) for value in value_tuple):
            continue
        row = _row_dict(value_tuple, role_cols)
        row["amount"] = _amount_text(row.get("income"), row.get("expense"))
        rows.append(row)
        row_numbers.append(row_index)
        if len(first_3) < 3:
            first_3.append([_cell_text(value) for value in value_tuple[:8]])
    return rows, row_numbers, first_3


def _row_dict(values: tuple[Any, ...], role_cols: dict[str, int]) -> dict[str, str]:
    role_keys = {
        "transaction_type": "label_type", "transaction_info": "label_info",
        "counterparty": "counterparty_name", "account_no": "counterparty_account",
        "serial_no": "bank_serial_no", "date": "date", "income": "income",
        "expense": "expense", "balance": "balance", "bank": "bank", "name_aux": "name_aux",
    }
    return {
        key: _cell_text(values[index]) if index < len(values) else ""
        for role, index in role_cols.items()
        for key in [role_keys.get(role, role)]
    }


def _subject_kind(rows: list[dict[str, str]], extracted: str, path: Path) -> tuple[str, str]:
    from src.feature.subject_kind_detector import SubjectKind, detect_subject_kind, extract_subject_name

    name = _first_value(rows, "name_aux") or extracted
    kind = detect_subject_kind(extract_subject_name(name, str(path)))
    if kind is SubjectKind.CORPORATE:
        return "对公", "corporate"
    if kind is SubjectKind.PERSONAL:
        return "个人", "personal"
    logger.warning("户类未知，分类字段按 personal 处理：%s", path.name)
    return "未知", "personal"


def _first_value(rows: list[dict[str, str]], key: str) -> str:
    return next((row[key] for row in rows if row.get(key)), "")


def _cell_text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _amount_text(income: str | None, expense: str | None) -> str:
    income_value = _to_float(income)
    expense_value = _to_float(expense)
    if income_value is None and expense_value is None:
        return ""
    return str((income_value or 0.0) - (expense_value or 0.0))


def _to_float(value: str | None) -> float | None:
    if not value:
        return None
    text = value.replace("，", ",").replace(",", "").strip()
    if text.startswith(("(", "（")) and text.endswith((")", "）")):
        text = "-" + text[1:-1]
    try:
        return float(text)
    except ValueError:
        logger.warning("金额解析失败：%s", value)
        return None


def _run_pipeline(conn: sqlite3.Connection, data: dict[str, Any], task_id: str, db_path: Path, q: Any) -> tuple[list[Any], Any]:
    from src.decision.decision_pipeline import run_classify_pipeline

    bm25, entity, periodic = _retrievers(db_path, conn)
    gen = run_classify_pipeline(
        conn, data["rows"], data["col_map"], data["subject_kind"], data["account_no"],
        task_id, bm25_retriever=bm25, entity_retriever=entity, periodic_retriever=periodic,
    )
    decisions: list[Any] = []
    total = max(len(data["rows"]), 1)
    last_pct = 10
    while True:
        try:
            decision = next(gen)
        except StopIteration as done:
            return decisions, done.value
        decisions.append(decision)
        pct = 10 + int(len(decisions) / total * 80)
        if pct > last_pct:
            _emit(q, Path(data.get("source_path", "")), pct, f"已处理 {len(decisions)}/{total} 行")
            last_pct = pct


def _retrievers(db_path: Path, conn: sqlite3.Connection) -> tuple[Any, Any, Any]:
    from src.retrieve.bm25_retriever import BM25Retriever
    from src.retrieve.entity_retriever import EntityRetriever
    from src.retrieve.periodic_retriever import PeriodicRetriever

    return BM25Retriever(db_path, conn), EntityRetriever(db_path, conn), PeriodicRetriever(db_path, conn)


def _write_sidecar(path: Path, data: dict[str, Any], decisions: list[Any], base_dir: Path) -> Any:
    from src.io_layer.sidecar_xlsx_writer import RowDecision, write_sidecar_xlsx

    sidecar_rows = [
        RowDecision(data["row_numbers"][d.row_index], d.label, d.info, d.confidence, _trace_text(d.trace))
        for d in decisions
        if d.row_index < len(data["row_numbers"])
    ]
    return write_sidecar_xlsx(
        path, sidecar_rows, data["sheet_name"], data["header_row"], data["data_start_row"],
        data["col_type_idx"], data["col_info_idx"], base_dir,
    )


def _trace_text(trace: Any) -> str:
    return f"{trace.level}|confidence={trace.confidence}|topk={','.join(trace.topk_ids)}"


def _summary_message(summary: Any) -> str:
    return (
        f"{_SUMMARY_PREFIX}total={summary.total_rows};"
        f"labeled={summary.labeled_count};blank={summary.blank_count}"
    )

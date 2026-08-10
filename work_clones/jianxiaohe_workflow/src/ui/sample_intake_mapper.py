"""样本入库 Excel 行到 SampleRow 的转换辅助。"""
from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import sqlite3

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _RowMapping:
    """样本入库行转换结果。"""

    subject_kind: str
    total_data_rows: int
    first_3_rows: list[list[str]]
    rows: list[Any]
    skipped_blank: int


def build_mapping(
    column_result: Any,
    sheet: Any,
    data_start_row: int,
    extracted_name: str,
    file_path: Path,
    is_from_classify: bool,
) -> _RowMapping:
    """将目标工作表数据转换为预览行和 dedup_engine.SampleRow。"""
    ensure_src_path()
    columns = _role_columns(column_result)
    raw_rows = _read_data_rows(sheet, data_start_row)
    subject_name = _subject_name(raw_rows, columns, extracted_name, file_path)
    subject_ui, subject_db = _subject_kind(subject_name)
    return _RowMapping(
        subject_kind=subject_ui,
        total_data_rows=len(raw_rows),
        first_3_rows=_preview_rows(raw_rows),
        rows=_sample_rows(raw_rows, columns, file_path, subject_db, is_from_classify),
        skipped_blank=_skipped_blank_label_count(raw_rows, columns),
    )


def detect_overwrite_need_confirm(conn: sqlite3.Connection, rows: list[Any]) -> list[dict]:
    """检测 auto 样本覆盖 human 样本前需要二次确认的行。"""
    ensure_src_path()
    from src.persistence.repo_samples import get_sample_by_dedup_key

    need_confirm: list[dict] = []
    for row in rows:
        existing = get_sample_by_dedup_key(conn, row.dedup_key)
        if existing and existing.get("label_source") == "human" and row.label_source == "auto":
            need_confirm.append(
                {
                    "row_index": row.row_index,
                    "dedup_key": row.dedup_key,
                    "existing_label_source": "human",
                    "new_label_source": "auto",
                }
            )
    return need_confirm


def ensure_src_path() -> None:
    """确保 src 目录可作为顶层包导入。"""
    src_dir = Path(__file__).resolve().parents[1]
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))


def _role_columns(column_result: Any) -> dict[Any, int]:
    result: dict[Any, int] = {}
    for match in tuple(column_result.matches) + tuple(column_result.needs_confirm):
        result[match.role] = match.col_index
    return result


def _read_data_rows(sheet: Any, data_start_row: int) -> list[tuple[int, tuple[Any, ...]]]:
    rows: list[tuple[int, tuple[Any, ...]]] = []
    for row_index, values in enumerate(sheet.iter_rows(min_row=data_start_row, values_only=True), start=data_start_row):
        row = tuple(values)
        if any(_cell_text(value) for value in row):
            rows.append((row_index, row))
    return rows


def _preview_rows(raw_rows: list[tuple[int, tuple[Any, ...]]]) -> list[list[str]]:
    return [[_cell_text(value) for value in values[:8]] for _, values in raw_rows[:3]]


def _subject_name(
    rows: list[tuple[int, tuple[Any, ...]]],
    columns: dict[Any, int],
    extracted_name: str,
    file_path: Path,
) -> str | None:
    from src.feature.subject_kind_detector import extract_subject_name
    from src.io_layer.column_identifier_types import ColumnRole

    name_cell = None
    col_index = columns.get(ColumnRole.NAME_AUX)
    if col_index is not None:
        name_cell = _first_non_empty(rows, col_index)
    return extract_subject_name(name_cell or extracted_name, str(file_path))


def _subject_kind(name: str | None) -> tuple[str, str]:
    from src.feature.subject_kind_detector import SubjectKind, detect_subject_kind

    kind = detect_subject_kind(name)
    if kind is SubjectKind.CORPORATE:
        return "对公", "corporate"
    if kind is SubjectKind.PERSONAL:
        return "个人", "personal"
    logger.warning("户类未知，入库字段按 personal 写入：%s", name)
    return "未知", "personal"


def _sample_rows(
    raw_rows: list[tuple[int, tuple[Any, ...]]],
    columns: dict[Any, int],
    file_path: Path,
    subject_kind: str,
    is_from_classify: bool,
) -> list[Any]:
    from src.io_layer.column_identifier_types import ColumnRole

    rows: list[Any] = []
    for row_index, values in raw_rows:
        if _value(values, columns, ColumnRole.TRANSACTION_TYPE) is None:
            continue
        rows.append(_sample_row(row_index, values, columns, file_path, subject_kind, is_from_classify))
    return rows


def _sample_row(
    row_index: int,
    values: tuple[Any, ...],
    columns: dict[Any, int],
    file_path: Path,
    subject_kind: str,
    is_from_classify: bool,
) -> Any:
    from src.dedup.dedup_engine import SampleRow
    from src.io_layer.column_identifier_types import ColumnRole

    label_type = _value(values, columns, ColumnRole.TRANSACTION_TYPE)
    label_info = _value(values, columns, ColumnRole.TRANSACTION_INFO)
    income = _value(values, columns, ColumnRole.INCOME)
    expense = _value(values, columns, ColumnRole.EXPENSE)
    net_amount = _net_amount(income, expense)
    return SampleRow(
        row_index=row_index,
        dedup_key=_dedup_key(values, columns),
        subject_kind=subject_kind,
        label_type=label_type,
        label_info=label_info,
        label_source="auto" if is_from_classify else "human",
        source_file=str(file_path),
        display_name=_value(values, columns, ColumnRole.NAME_AUX),
        legal_id=None,
        bank_name=_value(values, columns, ColumnRole.BANK),
        account_no=_value(values, columns, ColumnRole.ACCOUNT_NO),
        bank_serial_no=_value(values, columns, ColumnRole.SERIAL_NO),
        timestamp_raw=_value(values, columns, ColumnRole.DATE),
        income=income,
        expense=expense,
        balance=_value(values, columns, ColumnRole.BALANCE),
        counterparty_name=_value(values, columns, ColumnRole.COUNTERPARTY),
        freetext_concat=_freetext(values),
        org_mentions_json=None,
        person_mentions_json=None,
        net_amount=net_amount,
        balance_amount=_to_float(_value(values, columns, ColumnRole.BALANCE)),
        amount_bucket=_amount_bucket(net_amount),
        counterparty_hash=_counterparty_hash(values, columns),
    )


def _skipped_blank_label_count(
    raw_rows: list[tuple[int, tuple[Any, ...]]], columns: dict[Any, int]
) -> int:
    from src.io_layer.column_identifier_types import ColumnRole

    return sum(
        1
        for _, values in raw_rows
        if _value(values, columns, ColumnRole.TRANSACTION_TYPE) is None
    )


def _dedup_key(values: tuple[Any, ...], columns: dict[Any, int]) -> str:
    from src.dedup.dedup_key_builder import build_dedup_key
    from src.io_layer.column_identifier_types import ColumnRole

    income = _value(values, columns, ColumnRole.INCOME)
    expense = _value(values, columns, ColumnRole.EXPENSE)
    return build_dedup_key(
        {
            "date": _value(values, columns, ColumnRole.DATE),
            "amount": _amount_for_key(income, expense),
            "counterparty_name": _value(values, columns, ColumnRole.COUNTERPARTY),
            "counterparty_account": None,
            "bank_serial_no": _value(values, columns, ColumnRole.SERIAL_NO),
            "transaction_type": _value(values, columns, ColumnRole.TRANSACTION_TYPE),
            "balance": _value(values, columns, ColumnRole.BALANCE),
            "remark": _value(values, columns, ColumnRole.TRANSACTION_INFO),
        }
    )


def _value(values: tuple[Any, ...], columns: dict[Any, int], role: Any) -> str | None:
    col_index = columns.get(role)
    if col_index is None or col_index >= len(values):
        return None
    text = _cell_text(values[col_index])
    return text or None


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _first_non_empty(rows: list[tuple[int, tuple[Any, ...]]], col_index: int) -> str | None:
    for _, values in rows:
        if col_index < len(values) and _cell_text(values[col_index]):
            return _cell_text(values[col_index])
    return None


def _net_amount(income: str | None, expense: str | None) -> float | None:
    income_value = _to_float(income)
    expense_value = _to_float(expense)
    if income_value is None and expense_value is None:
        return None
    return (income_value or 0.0) - (expense_value or 0.0)


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None
    text = value.replace("，", ",").replace(",", "").strip()
    if text.startswith(("(", "（")) and text.endswith((")", "）")):
        text = "-" + text[1:-1]
    try:
        return float(text)
    except ValueError:
        logger.warning("金额解析失败：%s", value)
        return None


def _amount_for_key(income: str | None, expense: str | None) -> str | None:
    net = _net_amount(income, expense)
    if net is not None:
        return str(net)
    return income or expense


def _amount_bucket(net_amount: float | None) -> str | None:
    if net_amount is None:
        return None
    from src.feature.amount_bucket import bucket_amount

    bucket_id, _ = bucket_amount(net_amount)
    return str(bucket_id)


def _counterparty_hash(values: tuple[Any, ...], columns: dict[Any, int]) -> str | None:
    from src.feature.counterparty_hash import compute_counterparty_hash
    from src.io_layer.column_identifier_types import ColumnRole

    text = compute_counterparty_hash(None, None, _value(values, columns, ColumnRole.COUNTERPARTY))
    return text or None


def _freetext(values: tuple[Any, ...]) -> str:
    return " ".join(text for text in (_cell_text(value) for value in values) if text)

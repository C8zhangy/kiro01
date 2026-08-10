from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from openpyxl import Workbook

from src.bootstrap.logging_center import get_logger


TARGET_COLUMN_TITLE = "*交易类型"
DEFAULT_SCAN_ROWS = 5

_LOGGER = get_logger(__name__)


class IdentifyMode(Enum):
    """工作表识别模式。"""

    CLASSIFY = "classify"
    SAMPLE_IMPORT = "sample"


@dataclass(frozen=True)
class SheetIdentifyResult:
    """工作表识别结果。"""

    sheet_name: str
    header_row: int
    data_start_row: int


class NoTargetSheetError(Exception):
    """未找到目标工作表。"""


class MultipleTargetSheetError(Exception):
    """找到多个目标工作表。"""


def identify_target_sheet(
    workbook: Workbook, mode: IdentifyMode
) -> SheetIdentifyResult:
    """识别目标工作表并定位数据起始行（仅限单 sheet 场景）。"""
    results = identify_all_target_sheets(workbook, mode)
    if len(results) > 1:
        _LOGGER.info("找到 %d 个目标工作表，返回第一个：%s", len(results), results[0].sheet_name)
    return results[0]


def identify_all_target_sheets(
    workbook: Workbook, mode: IdentifyMode
) -> list[SheetIdentifyResult]:
    """识别所有符合条件的目标工作表。

    Returns:
        非空列表，每个元素对应一个目标 sheet。

    Raises:
        NoTargetSheetError: 没有任何 sheet 包含目标列时抛出。
    """
    candidates: list[SheetIdentifyResult] = []
    for sheet in workbook.worksheets:
        header_row, data_start_row = _try_locate_data_start_row(sheet)
        if header_row == 0:
            continue
        if mode is IdentifyMode.CLASSIFY and not _target_column_is_empty(
            sheet, header_row
        ):
            continue
        candidates.append(
            SheetIdentifyResult(
                sheet_name=sheet.title,
                header_row=header_row,
                data_start_row=data_start_row,
            )
        )

    if not candidates:
        raise NoTargetSheetError(f"未找到含 {TARGET_COLUMN_TITLE} 的目标工作表")

    for c in candidates:
        _LOGGER.info("目标工作表识别完成：%s", c.sheet_name)
    return candidates


def locate_data_start_row(
    sheet: Any, max_scan_rows: int = DEFAULT_SCAN_ROWS
) -> tuple[int, int]:
    """扫描前max_scan_rows行，返回(header_row, data_start_row)。"""
    header_row, data_start_row = _try_locate_data_start_row(sheet, max_scan_rows)
    if header_row == 0:
        raise NoTargetSheetError(f"前 {max_scan_rows} 行未找到 {TARGET_COLUMN_TITLE} 列")
    return header_row, data_start_row


def _try_locate_data_start_row(
    sheet: Any, max_scan_rows: int = DEFAULT_SCAN_ROWS
) -> tuple[int, int]:
    scan_rows = max(max_scan_rows, 0)
    if scan_rows == 0:
        return 0, 0
    for row_index, row in enumerate(
        sheet.iter_rows(max_row=scan_rows, values_only=True),
        start=1,
    ):
        if _target_column_index(row) is not None:
            return row_index, row_index + 1
    return 0, 0


def _target_column_is_empty(sheet: Any, header_row: int) -> bool:
    column_index = _target_column_index(_row_values(sheet, header_row))
    if column_index is None:
        return False
    for row in sheet.iter_rows(min_row=header_row + 1, values_only=True):
        value = row[column_index] if column_index < len(row) else None
        if _cell_has_value(value):
            return False
    return True


def _row_values(sheet: Any, row_index: int) -> tuple[object, ...]:
    rows = sheet.iter_rows(
        min_row=row_index,
        max_row=row_index,
        values_only=True,
    )
    return tuple(next(rows, ()))


def _target_column_index(row: tuple[object, ...]) -> int | None:
    for index, value in enumerate(row):
        if isinstance(value, str) and value.strip() == TARGET_COLUMN_TITLE:
            return index
    return None


def _cell_has_value(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True

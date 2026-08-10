from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from src.bootstrap.config_loader import load_config
from src.bootstrap.logging_center import get_logger
from src.bootstrap.sqlite_schema import BUSINESS_TABLES


EXCEL_ROW_LIMIT = 500_000
TARGET_SUFFIX = ".xlsx"
EXPECTED_TABLES = (
    "import_batches",
    "samples",
    "entity_dict",
    "periodic_cache",
    "task_history",
    "decision_log",
)

_LOGGER = get_logger(__name__)
_PERSON_NAME_PATTERN = re.compile(r"^[\u4e00-\u9fff]{2,4}$")
_NAME_SEPARATOR_PATTERN = re.compile(r"[_\-\s]+")


@dataclass(frozen=True)
class ExcelReadResult:
    """Excel读取结果。"""

    workbook: Workbook
    file_path: Path
    extracted_name: str


class ExcelFormatError(Exception):
    """非.xlsx格式。"""


class ExcelRowLimitError(Exception):
    """数据行≥50万。"""


class ExcelEmptyDataError(Exception):
    """数据行=0。"""


def read_excel(file_path: Path) -> ExcelReadResult:
    """读取.xlsx文件，校验格式/行数，抽取文件名姓名。"""
    path = Path(file_path).expanduser().resolve()
    _assert_xlsx_format(path)
    _assert_dependencies_ready()
    row_limit = _load_row_limit()

    try:
        # 不使用 read_only=True：read_only 是单次流式读取，iter_rows 消费后无法倒回，
        # 导致 _assert_row_bounds 和后续 build_mapping 的多次 iter_rows 互相干扰。
        # data_only=True 保留，确保读取计算值而非公式。
        workbook = load_workbook(path, data_only=True)
    except (InvalidFileException, BadZipFile) as exc:
        raise ExcelFormatError(f"无法读取 .xlsx 文件：{path}") from exc

    try:
        _assert_row_bounds(workbook, row_limit)
    except Exception:
        workbook.close()
        raise

    extracted_name = extract_name_from_filename(path)
    if not extracted_name:
        _LOGGER.warning("未能从文件名识别姓名：%s", path.name)
    _LOGGER.info("Excel 文件读取完成：%s", path.name)
    return ExcelReadResult(
        workbook=workbook,
        file_path=path,
        extracted_name=extracted_name,
    )


def extract_name_from_filename(file_path: Path) -> str:
    """从文件名中抽取姓名（§4.1.1规则）。"""
    stem = Path(file_path).stem.strip()
    if not stem:
        return ""
    token = _NAME_SEPARATOR_PATTERN.split(stem, maxsplit=1)[0].strip()
    if _PERSON_NAME_PATTERN.fullmatch(token):
        return token
    return ""


def _assert_dependencies_ready() -> None:
    missing_tables = set(EXPECTED_TABLES).difference(BUSINESS_TABLES)
    if missing_tables:
        joined = ", ".join(sorted(missing_tables))
        raise RuntimeError(f"SQLite 依赖表缺失：{joined}")


def _assert_xlsx_format(file_path: Path) -> None:
    if file_path.suffix.lower() != TARGET_SUFFIX:
        raise ExcelFormatError(f"仅支持 .xlsx 文件：{file_path}")


def _load_row_limit() -> int:
    load_config()
    return EXCEL_ROW_LIMIT


def _assert_row_bounds(workbook: Workbook, row_limit: int) -> None:
    if not any(_sheet_has_any_value(sheet) for sheet in workbook.worksheets):
        raise ExcelEmptyDataError("Excel 数据行为空")

    # 普通模式下 max_row 直接可用，无需流式解析
    estimated_rows = sum(_sheet_max_row(sheet) for sheet in workbook.worksheets)
    if estimated_rows >= row_limit:
        raise ExcelRowLimitError(f"Excel 数据行数达到上限：{row_limit}")


def _sheet_max_row(sheet: object) -> int:
    max_row = getattr(sheet, "max_row", 0)
    if not isinstance(max_row, int):
        return 0
    return max_row


def _sheet_has_any_value(sheet: object) -> bool:
    cells = getattr(sheet, "_cells", {})
    values = cells.values() if hasattr(cells, "values") else ()
    return any(_cell_has_value(getattr(cell, "value", None)) for cell in values)


def _cell_has_value(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True

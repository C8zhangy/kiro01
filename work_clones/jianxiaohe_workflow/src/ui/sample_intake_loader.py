"""样本入库文件加载器：Excel 读取、工作表识别、行组装、来源判断。"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .sample_intake_mapper import (
    build_mapping,
    detect_overwrite_need_confirm,
    ensure_src_path,
)

logger = logging.getLogger(__name__)

_CLASSIFY_DIR_KEYWORDS = ("打标分类", "classified", "labeled", "标注")
_CLASSIFY_FILE_KEYWORDS = (".监小盒.", "_classified", "_sidecar", "_labeled", "_标注")


@dataclass(frozen=True)
class IntakeFileData:
    """Excel 文件读取与识别结果。"""

    file_path: Path
    sheet_name: str
    data_start_row: int
    total_data_rows: int
    first_3_rows: list[list[str]]
    subject_kind: str
    is_from_classify: bool
    rows: list
    header_row: int


def is_classify_file(file_path: Path) -> bool:
    """判断文件是否为打标结果文件。

    Args:
        file_path: 文件路径。

    Returns:
        True 表示来自打标结果。
    """
    parent_name = file_path.parent.name.lower()
    file_name = file_path.name.lower()
    return any(k.lower() in parent_name for k in _CLASSIFY_DIR_KEYWORDS) or any(
        k.lower() in file_name for k in _CLASSIFY_FILE_KEYWORDS
    )


def prepare_intake_file(
    conn: sqlite3.Connection, file_path: Path
) -> IntakeFileData | None:
    """读取 Excel 并构建入库文件数据，失败返回 None。

    Args:
        conn: 数据库连接，用于列识别缓存。
        file_path: 待入库的 .xlsx 文件路径。

    Returns:
        IntakeFileData 或 None。
    """
    try:
        logger.info("开始读取 Excel: %s", file_path.name)
        excel_result = _read_excel(file_path)
        logger.info("Excel 读取完成，开始识别工作表: %s", file_path.name)
        try:
            result = _prepare_workbook(conn, file_path, excel_result)
            logger.info("工作表识别完成: %s", file_path.name)
            return result
        finally:
            excel_result.workbook.close()
    except Exception:
        logger.exception("准备入库文件失败: %s", file_path.name)
        return None


def _read_excel(file_path: Path) -> Any:
    ensure_src_path()
    from src.io_layer.excel_reader import read_excel

    return read_excel(file_path)


def _prepare_workbook(
    conn: sqlite3.Connection, file_path: Path, excel_result: Any
) -> IntakeFileData:
    ensure_src_path()
    from src.io_layer.column_identifier import identify_columns
    from src.io_layer.sheet_identifier import IdentifyMode, identify_all_target_sheets

    all_sheets = identify_all_target_sheets(excel_result.workbook, IdentifyMode.SAMPLE_IMPORT)
    from_classify = is_classify_file(file_path)

    all_rows: list[Any] = []
    first_3: list[list[str]] = []
    total_data_rows = 0
    last_sheet_name = ""
    last_data_start_row = 0
    last_header_row = 0
    subject_kind = "未知"

    for sheet_info in all_sheets:
        logger.info("开始处理工作表 '%s'（%d/%d）", sheet_info.sheet_name, all_sheets.index(sheet_info) + 1, len(all_sheets))
        sheet = excel_result.workbook[sheet_info.sheet_name]
        try:
            column_result = identify_columns(sheet, sheet_info.header_row, conn)
        except Exception:
            logger.warning("工作表 '%s' 列识别失败，跳过", sheet_info.sheet_name, exc_info=True)
            continue
        logger.info("工作表 '%s' 列识别完成，开始组装行数据", sheet_info.sheet_name)
        mapping = build_mapping(
            column_result=column_result,
            sheet=sheet,
            data_start_row=sheet_info.data_start_row,
            extracted_name=excel_result.extracted_name or "",
            file_path=file_path,
            is_from_classify=from_classify,
        )
        all_rows.extend(mapping.rows)
        total_data_rows += mapping.total_data_rows
        if not first_3:
            first_3 = mapping.first_3_rows
            subject_kind = mapping.subject_kind
        last_sheet_name = sheet_info.sheet_name
        last_data_start_row = sheet_info.data_start_row
        last_header_row = sheet_info.header_row
        logger.info("工作表 '%s' 读取完成：%d 行", sheet_info.sheet_name, mapping.total_data_rows)

    sheet_names = "、".join(s.sheet_name for s in all_sheets)
    display_name = sheet_names if len(all_sheets) > 1 else last_sheet_name

    return IntakeFileData(
        file_path=file_path,
        sheet_name=display_name,
        data_start_row=last_data_start_row,
        total_data_rows=total_data_rows,
        first_3_rows=first_3,
        subject_kind=subject_kind,
        is_from_classify=from_classify,
        rows=all_rows,
        header_row=last_header_row,
    )

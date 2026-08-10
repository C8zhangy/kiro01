"""src/io_layer/sidecar_xlsx_writer.py — 边车xlsx写入"""
from __future__ import annotations

import hashlib
import io
import logging
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter

from src.bootstrap.atomic_writer import AtomicWriter
from src.bootstrap.logging_center import get_logger

_LOGGER = get_logger(__name__)

# 条件格式 4 档颜色（置信度区间 → 背景色）
_CF_RULES: list[tuple[str, str, str, str]] = [
    (">=", "80", "C6EFCE", "006100"),   # 高：绿
    (">=", "60", "FFEB9C", "9C6500"),   # 中：黄
    (">=", "40", "FFCCCC", "9C0006"),   # 低：红
    (">=", "0",  "F2F2F2", "595959"),   # 极低：灰
]

_GREY_RGB_VARIANTS = {"FFD9D9D9", "00D9D9D9", "D9D9D9"}  # openpyxl alpha 前缀不稳定


@dataclass(frozen=True)
class RowDecision:
    """单行决策结果，由上游决策模块填充。"""

    row_index: int   # 数据行号（1-based，对应 openpyxl 行号）
    label: str       # 交易类型
    info: str        # 交易信息
    confidence: int  # 0-100 整数
    trace: str       # 决策依据摘要


@dataclass(frozen=True)
class SidecarWriteResult:
    """写入结果。"""

    output_path: Path   # 输出文件完整路径
    backup_path: Path   # 原文件备份路径
    rows_written: int   # 实际写入行数
    rows_skipped: int   # 跳过行数（灰色+已标）


def write_sidecar_xlsx(
    source_path: Path,
    decisions: list[RowDecision],
    target_sheet_name: str,
    header_row: int,
    data_start_row: int,
    col_type_idx: int,
    col_info_idx: int,
    base_dir: Path,
) -> SidecarWriteResult:
    """
    将决策结果写入边车xlsx副本。

    Args:
        source_path: 原始xlsx文件路径
        decisions: 各行决策列表
        target_sheet_name: 目标工作表名称
        header_row: 表头行号（1-based）
        data_start_row: 数据起始行号（1-based）
        col_type_idx: *交易类型 列索引（1-based）
        col_info_idx: *交易信息 列索引（1-based）
        base_dir: 项目根目录（含 02/03 子目录）

    Returns:
        SidecarWriteResult

    Raises:
        FileNotFoundError: 源文件不存在
        PermissionError: 文件被占用
    """
    if not source_path.exists():
        raise FileNotFoundError(f"源文件不存在：{source_path}")

    backup_dir = base_dir / "02 原始文件"
    output_dir = base_dir / "03 打标分类"

    backup_path = backup_dir / source_path.name
    _LOGGER.info("备份原文件：%s → %s", source_path, backup_path)
    shutil.copy2(source_path, backup_path)

    output_filename = _generate_output_filename(source_path)
    output_path = output_dir / output_filename

    wb = load_workbook(source_path, keep_vba=False)
    ws = wb[target_sheet_name]

    # 确定追加列位置（末尾两列）
    max_col = ws.max_column or 0
    col_confidence = max_col + 1
    col_trace = max_col + 2
    conf_letter = get_column_letter(col_confidence)
    trace_letter = get_column_letter(col_trace)

    # 写表头
    ws.cell(row=header_row, column=col_confidence, value="*置信度")
    ws.cell(row=header_row, column=col_trace, value="*决策依据")

    decision_map: dict[int, RowDecision] = {d.row_index: d for d in decisions}
    rows_written = 0
    rows_skipped = 0

    # 确定数据末尾行
    data_end_row = data_start_row - 1
    for row_num in range(data_start_row, ws.max_row + 1):
        if any(ws.cell(row=row_num, column=c).value is not None
               for c in range(1, (ws.max_column or 1) + 1)):
            data_end_row = row_num

    for row_num in range(data_start_row, data_end_row + 1):
        if _is_grey_row(ws, row_num):
            rows_skipped += 1
            _LOGGER.debug("跳过灰色行：%d", row_num)
            continue

        if _has_existing_label(ws, row_num, col_type_idx):
            ws.cell(row=row_num, column=col_confidence, value=-1)
            rows_skipped += 1
            _LOGGER.debug("已标行保留原值，置信度写-1：%d", row_num)
            continue

        dec = decision_map.get(row_num)
        if dec is None:
            _LOGGER.debug("无决策数据，跳过行：%d", row_num)
            rows_skipped += 1
            continue

        ws.cell(row=row_num, column=col_type_idx, value=dec.label)
        ws.cell(row=row_num, column=col_info_idx, value=dec.info)
        ws.cell(row=row_num, column=col_confidence, value=dec.confidence)
        ws.cell(row=row_num, column=col_trace, value=dec.trace)
        rows_written += 1

    _apply_confidence_conditional_format(ws, conf_letter, data_start_row, data_end_row)

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    raw = buf.getvalue()

    writer = AtomicWriter(output_path)
    with writer as f:
        f.write(raw)

    _LOGGER.info(
        "边车xlsx写入完成：%s，写入%d行，跳过%d行",
        output_path, rows_written, rows_skipped,
    )
    return SidecarWriteResult(
        output_path=output_path,
        backup_path=backup_path,
        rows_written=rows_written,
        rows_skipped=rows_skipped,
    )


def _is_grey_row(ws, row: int) -> bool:
    """判断行是否为灰色 D9D9D9 填充（任一单元格匹配即为灰色行）。"""
    for cell in ws[row]:
        fill = cell.fill
        if fill and fill.fill_type not in (None, "none"):
            rgb = _normalize_rgb(fill.fgColor)
            if rgb and rgb.upper() in _GREY_RGB_VARIANTS:
                return True
    return False


def _normalize_rgb(color) -> str | None:
    """将 openpyxl Color 归一化为 8 位 ARGB 字符串，不支持 theme/indexed 返回 None。"""
    if color is None:
        return None
    ctype = getattr(color, "type", None)
    if ctype == "rgb":
        return color.rgb
    if ctype is None:
        val = getattr(color, "value", None)
        if isinstance(val, str) and len(val) in (6, 8):
            return val
    return None


def _has_existing_label(ws, row: int, col_type_idx: int) -> bool:
    """判断该行 *交易类型 是否已有非空值。"""
    val = ws.cell(row=row, column=col_type_idx).value
    if val is None:
        return False
    return bool(str(val).strip())


def _apply_confidence_conditional_format(
    ws, col_letter: str, data_start_row: int, data_end_row: int
) -> None:
    """对 *置信度 列应用 4 档 CellIsRule 条件格式。"""
    if data_end_row < data_start_row:
        return
    cf_range = f"{col_letter}{data_start_row}:{col_letter}{data_end_row}"
    for operator, threshold, bg_hex, font_hex in _CF_RULES:
        fill = PatternFill(fill_type="solid", fgColor=bg_hex)
        rule = CellIsRule(
            operator=operator,
            formula=[threshold],
            fill=fill,
        )
        ws.conditional_formatting.add(cf_range, rule)
    _LOGGER.debug("条件格式已应用：%s", cf_range)


def _generate_output_filename(source_path: Path) -> str:
    """生成输出文件名：[YYYYMMDD_HHMMSS]原文件名.监小盒.xlsx"""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = source_path.stem
    return f"[{ts}]{stem}.监小盒.xlsx"


def _md5_file(path: Path) -> str:
    """计算文件 MD5。"""
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

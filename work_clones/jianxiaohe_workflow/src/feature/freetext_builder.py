"""自由文本拼接模块。"""
from __future__ import annotations

from typing import Sequence, Any

from src.feature.cell_type_probe import CellType

_SKIP_TYPES = {CellType.SEQUENCE, CellType.EMPTY}


def build_freetext_concat(row_values: Sequence[Any], cell_types: Sequence[CellType]) -> str:
    """将非 SEQUENCE/EMPTY 类型单元格拼接为单字符串，空格分隔。"""
    parts = [
        str(v).strip()
        for v, t in zip(row_values, cell_types)
        if t not in _SKIP_TYPES and str(v).strip()
    ]
    return " ".join(parts)

"""单行特征汇总数据类。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from src.feature.cell_type_probe import CellType


@dataclass(frozen=True, slots=True)
class FeatureRow:
    """单行交易特征汇总。"""

    freetext_concat: str
    entity_hits: List[str]
    counterparty_hash: str
    amount_bucket: int
    net_amount_log: float
    cell_types: List[CellType]

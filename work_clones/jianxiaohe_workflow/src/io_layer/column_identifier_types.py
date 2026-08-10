"""列识别共享类型定义（ColumnRole、ColumnMatch、ColumnIdentifyResult、异常）。"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ColumnRole(Enum):
    """列角色枚举。"""

    TRANSACTION_TYPE = "transaction_type"
    TRANSACTION_INFO = "transaction_info"
    BANK = "bank"
    COUNTERPARTY = "counterparty"
    ACCOUNT_NO = "account_no"
    SERIAL_NO = "serial_no"
    DATE = "date"
    INCOME = "income"
    EXPENSE = "expense"
    BALANCE = "balance"
    NAME_AUX = "name_aux"


@dataclass(frozen=True)
class ColumnMatch:
    """单列匹配结果。"""

    role: ColumnRole
    col_index: int
    header_text: str
    confidence: float


@dataclass(frozen=True)
class ColumnIdentifyResult:
    """列识别汇总结果。"""

    matches: tuple[ColumnMatch, ...]
    needs_confirm: tuple[ColumnMatch, ...]
    missing_required: tuple[ColumnRole, ...]


class MissingRequiredColumnsError(Exception):
    """必需锚定列缺失。"""

    def __init__(self, missing: tuple[ColumnRole, ...]) -> None:
        names = ", ".join(r.value for r in missing)
        super().__init__(f"缺失必需锚定列：{names}")
        self.missing = missing

"""列指纹识别：通过数据采样正则推断列角色。"""
from __future__ import annotations

import re

from src.io_layer.column_identifier_types import ColumnMatch, ColumnRole

_RE_DATE = re.compile(r"^\d{4}[-/年]\d{1,2}[-/月]\d{1,2}|^\d{8}$")
_RE_ACCOUNT = re.compile(r"^\d{10,25}$")
_RE_SERIAL = re.compile(r"^[A-Za-z0-9]{6,30}$")
_RE_AMOUNT = re.compile(r"^-?\d+(\.\d+)?$")

_INCOME_KW = ("收入", "入账", "贷")
_EXPENSE_KW = ("支出", "出账", "借")
_BALANCE_KW = ("余额", "结余")


def fingerprint_column(
    col_idx: int,
    header: str,
    samples: list[str],
) -> ColumnMatch | None:
    """通过数据指纹识别列角色。

    Args:
        col_idx: 列索引（0-based）。
        header: 表头文本。
        samples: 采样数据字符串列表。

    Returns:
        ColumnMatch 或 None（无法识别时）。
    """
    non_empty = [s for s in samples if s]
    if not non_empty:
        return None

    scores: list[tuple[float, ColumnRole]] = []
    _score_date(non_empty, scores)
    _score_amount(non_empty, header, scores)
    _score_account_serial(non_empty, scores)

    if not scores:
        return None

    confidence, role = max(scores, key=lambda x: x[0])
    if confidence < 0.3:
        return None
    return ColumnMatch(role=role, col_index=col_idx, header_text=header, confidence=round(confidence, 4))


def _score_date(non_empty: list[str], scores: list[tuple[float, ColumnRole]]) -> None:
    """日期列评分。"""
    hit = sum(1 for s in non_empty if _RE_DATE.match(s))
    if hit:
        scores.append((hit / len(non_empty), ColumnRole.DATE))


def _score_amount(
    non_empty: list[str],
    header: str,
    scores: list[tuple[float, ColumnRole]],
) -> None:
    """金额类列评分（收入/支出/余额）。"""
    hit = sum(1 for s in non_empty if _RE_AMOUNT.match(s))
    if not hit:
        return
    ratio = hit / len(non_empty)
    if any(kw in header for kw in _INCOME_KW):
        scores.append((ratio, ColumnRole.INCOME))
    elif any(kw in header for kw in _EXPENSE_KW):
        scores.append((ratio, ColumnRole.EXPENSE))
    elif any(kw in header for kw in _BALANCE_KW):
        scores.append((ratio, ColumnRole.BALANCE))
    else:
        neg = sum(1 for s in non_empty if s.startswith("-")) / len(non_empty)
        role = ColumnRole.EXPENSE if neg > 0.3 else ColumnRole.BALANCE
        scores.append((ratio * (0.8 if neg > 0.3 else 0.6), role))


def _score_account_serial(non_empty: list[str], scores: list[tuple[float, ColumnRole]]) -> None:
    """账号/流水号列评分。"""
    account_hit = sum(1 for s in non_empty if _RE_ACCOUNT.match(s))
    serial_hit = sum(1 for s in non_empty if _RE_SERIAL.match(s) and not _RE_ACCOUNT.match(s))
    if account_hit:
        scores.append((account_hit / len(non_empty), ColumnRole.ACCOUNT_NO))
    if serial_hit:
        scores.append((serial_hit / len(non_empty) * 0.85, ColumnRole.SERIAL_NO))

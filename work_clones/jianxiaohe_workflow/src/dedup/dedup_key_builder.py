"""去重键构建模块：8字段 canonical 规范化 → sha256 hex digest。"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from decimal import Decimal, InvalidOperation

logger = logging.getLogger(__name__)

# 8 个字段的固定顺序（保证 hash 稳定）
_FIELD_ORDER = (
    "date",
    "amount",
    "counterparty_name",
    "counterparty_account",
    "bank_serial_no",
    "transaction_type",
    "balance",
    "remark",
)

_EMPTY = "<EMPTY>"

# 日期规范化：统一为 YYYY-MM-DD
_DATE_PATTERN = re.compile(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})")


def canonicalize_field(value: str | None, role: str) -> str:
    """按角色规范化单字段。空值→'<EMPTY>'；金额去逗号；日期统一格式等。

    Args:
        value: 原始字段值，可为 None。
        role: 字段角色，对应 _FIELD_ORDER 中的键名。

    Returns:
        规范化后的字符串，空值返回 '<EMPTY>'。
    """
    if value is None or value.strip() == "":
        return _EMPTY
    v = value.strip()

    if role == "amount" or role == "balance":
        return _normalize_amount(v)
    if role == "date":
        return _normalize_date(v)
    return v


def build_dedup_key(fields: dict[str, str | None]) -> str:
    """8字段 canonical → JSON数组 → sha256 hex digest。

    Args:
        fields: 键为 _FIELD_ORDER 中的字段名，值为原始字符串或 None。

    Returns:
        sha256 hex digest 字符串（64位）。
    """
    canonical = [canonicalize_field(fields.get(k), k) for k in _FIELD_ORDER]
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _normalize_amount(v: str) -> str:
    """金额规范化：去逗号、括号负数→负号、转 Decimal 再 str。"""
    # "(500)" 或 "（500）" 视为负数
    v = v.replace("，", ",").replace("（", "(").replace("）", ")")
    negative = False
    if v.startswith("(") and v.endswith(")"):
        negative = True
        v = v[1:-1]
    v = v.replace(",", "").strip()
    if negative and not v.startswith("-"):
        v = "-" + v
    try:
        return str(Decimal(v))
    except InvalidOperation:
        logger.warning("_normalize_amount: 无法解析金额 %r，原样返回", v)
        return v


def _normalize_date(v: str) -> str:
    """日期规范化：统一为 YYYY-MM-DD。"""
    m = _DATE_PATTERN.search(v)
    if m:
        y, mo, d = m.group(1), m.group(2).zfill(2), m.group(3).zfill(2)
        return f"{y}-{mo}-{d}"
    return v

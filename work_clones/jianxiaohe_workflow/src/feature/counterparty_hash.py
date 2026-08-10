"""对方哈希计算模块。"""
from __future__ import annotations

import hashlib


def compute_counterparty_hash(
    account_no: str | None,
    card_no: str | None,
    name: str | None,
) -> str:
    """将对方账号/卡号/名称拼接后取 SHA-256 前16位hex。全None返回空串。"""
    parts = [v for v in (account_no, card_no, name) if v is not None]
    if not parts:
        return ""
    raw = "|".join(parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]

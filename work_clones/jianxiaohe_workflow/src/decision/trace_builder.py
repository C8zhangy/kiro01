"""src/decision/trace_builder.py — 决策 trace 构建"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Sequence

logger = logging.getLogger(__name__)

_LEVEL_HIGH = "high"
_LEVEL_MEDIUM = "medium"
_LEVEL_LOW = "low"
_LEVEL_BLANK = "blank"


@dataclass(frozen=True)
class DecisionTrace:
    """单行决策 trace 摘要。"""

    row_index: int
    level: str          # "high" | "medium" | "low" | "blank"
    confidence: int
    label: str | None
    topk_ids: tuple[str, ...]  # Top-K 使用的 sample_id


def build_trace(
    row_index: int,
    vote_result: object,
    used_candidates: Sequence[object],
) -> DecisionTrace:
    """
    构建单行决策 trace 摘要（HR-3）。

    Args:
        row_index: 当前行索引（0-based）。
        vote_result: VoteResult 投票结果。
        used_candidates: 参与投票的候选样本列表。

    Returns:
        DecisionTrace 摘要。
    """
    confidence: int = getattr(vote_result, "confidence", 0)
    is_blank: bool = getattr(vote_result, "is_blank", True)
    label: str | None = getattr(vote_result, "label", None)

    if is_blank:
        level = _LEVEL_BLANK
    elif confidence >= 71:
        level = _LEVEL_HIGH
    elif confidence >= 40:
        level = _LEVEL_MEDIUM
    else:
        level = _LEVEL_LOW

    topk_ids = tuple(
        getattr(c, "sample_id", "") for c in used_candidates
    )

    logger.debug(
        "build_trace: row=%d level=%s confidence=%d label=%s topk_ids=%s",
        row_index, level, confidence, label, topk_ids,
    )
    return DecisionTrace(
        row_index=row_index,
        level=level,
        confidence=confidence,
        label=label,
        topk_ids=topk_ids,
    )

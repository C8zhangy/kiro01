"""src/retrieve/topk_voter.py — Top-K 投票决策模块"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from typing import Sequence

from src.decision.confidence_policy import compute_confidence

logger = logging.getLogger(__name__)

_DEFAULT_K = 7
_DEFAULT_MIN_RRF = 0.01


@dataclass(frozen=True)
class VoteResult:
    """投票决策结果。"""

    label: str | None          # None 表示留空
    confidence: int            # 0-99
    is_blank: bool             # True 时前端标记为待人工
    winning_source: str | None # "human" | "auto" | None
    vote_counts: dict[str, int]  # 标签 -> 票数


@dataclass(frozen=True)
class CandidateSample:
    """带标签的候选样本（从 DB 查出）。"""

    sample_id: str
    rrf_score: float
    label_type: str | None
    label_info: str | None
    label_source: str          # "human" | "auto"
    counterparty_name: str | None
    freetext_concat: str | None


def vote_topk(
    candidates: Sequence[CandidateSample],
    k: int = _DEFAULT_K,
    min_rrf_score: float = _DEFAULT_MIN_RRF,
) -> VoteResult:
    """
    对 Top-K 候选执行投票决策，返回标签与置信度。

    实现 §6.6.1 边界决策表全部 7 种情况：
    1. 候选 < 3 → 留空, confidence 0-39
    2. 候选 3-6 → 按实际数计算, 封顶 75
    3. Top-1 RRF < min_rrf_score → 留空
    4. 标签并列 → 留空, confidence 40-55
    5. human vs auto 冲突 → human 优先; human 票少降 10
    6. ≥ 5/7 一致 → confidence 71-99
    7. 3-4/7 一致 → confidence 40-70, 留空

    Args:
        candidates: 候选样本列表（已按 rrf_score 降序）。
        k: 取前 K 个参与投票。
        min_rrf_score: Top-1 RRF 分数最低阈值。

    Returns:
        VoteResult 投票决策结果。
    """
    top_k = list(candidates[:k])
    total = len(top_k)

    # 情况1：候选 < 3 → 留空
    if total < 3:
        logger.debug("候选数 %d < 3，强制留空", total)
        return VoteResult(
            label=None, confidence=0, is_blank=True,
            winning_source=None, vote_counts={},
        )

    # 情况3：Top-1 RRF 分数低于阈值 → 强制留空
    if top_k[0].rrf_score < min_rrf_score:
        logger.debug("Top-1 RRF=%.4f < %.4f，强制留空", top_k[0].rrf_score, min_rrf_score)
        return VoteResult(
            label=None, confidence=0, is_blank=True,
            winning_source=None, vote_counts={},
        )

    # 统计各标签票数（忽略 label_type 为 None 的候选）
    valid = [c for c in top_k if c.label_type is not None]
    vote_counts: dict[str, int] = Counter(c.label_type for c in valid)

    if not vote_counts:
        return VoteResult(
            label=None, confidence=0, is_blank=True,
            winning_source=None, vote_counts={},
        )

    # 找出最高票数
    max_votes = max(vote_counts.values())
    top_labels = [lb for lb, cnt in vote_counts.items() if cnt == max_votes]

    # 情况4：标签并列 → 留空
    if len(top_labels) > 1:
        logger.debug("标签并列 %s，留空", top_labels)
        return VoteResult(
            label=None, confidence=45, is_blank=True,
            winning_source=None, vote_counts=dict(vote_counts),
        )

    winning_label = top_labels[0]

    # 统计 winning_label 中 human / auto 票数
    human_count = sum(
        1 for c in valid if c.label_type == winning_label and c.label_source == "human"
    )
    auto_count = sum(
        1 for c in valid if c.label_type == winning_label and c.label_source == "auto"
    )

    # 检测跨标签 human/auto 冲突：
    # 情况A：winning_label 内同时有 human 和 auto（同标签冲突）
    # 情况B：winning_label 全是 human，但其他标签有 auto 票（跨标签冲突）
    other_auto_count = sum(
        1 for c in valid if c.label_type != winning_label and c.label_source == "auto"
    )
    has_conflict = (human_count > 0 and auto_count > 0) or (
        human_count > 0 and auto_count == 0 and other_auto_count > 0
    )

    # 情况5：human 优先——winning_label 全是 human 时，跨标签冲突不留空
    winning_source: str | None
    if human_count > 0:
        winning_source = "human"
    elif auto_count > 0:
        winning_source = "auto"
    else:
        winning_source = None

    confidence, is_blank = compute_confidence(
        total_candidates=total,
        vote_counts=dict(vote_counts),
        k=k,
        top1_rrf=top_k[0].rrf_score,
        min_rrf_score=min_rrf_score,
        has_human_auto_conflict=has_conflict,
        human_count=human_count,
        auto_count=auto_count,
    )

    # 情况5 覆盖：winning_label 全是 human（跨标签冲突）→ 强制不留空
    if human_count > 0 and auto_count == 0 and other_auto_count > 0:
        is_blank = False

    logger.debug(
        "投票结果: label=%s confidence=%d is_blank=%s source=%s",
        winning_label, confidence, is_blank, winning_source,
    )
    return VoteResult(
        label=None if is_blank else winning_label,
        confidence=confidence,
        is_blank=is_blank,
        winning_source=winning_source,
        vote_counts=dict(vote_counts),
    )

"""src/decision/confidence_policy.py — 置信度计算策略"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_CONFLICT_PENALTY = 10
_SMALL_SAMPLE_CAP = 75

# 高一致度阈值：≥ 5/7（可按 k 比例计算）
_HIGH_AGREE_THRESHOLD = 5


def compute_confidence(
    total_candidates: int,
    vote_counts: dict[str, int],
    k: int,
    top1_rrf: float,
    min_rrf_score: float,
    has_human_auto_conflict: bool,
    human_count: int,
    auto_count: int,
) -> tuple[int, bool]:
    """
    计算置信度并判定是否留空。

    离散分支判定（§6.6.1）：
    - 候选 < 3 或 Top-1 RRF < min_rrf_score → confidence 0, blank
    - 标签并列 → confidence 45, blank
    - max_votes >= ceil(5/7 * total) → 高一致度，confidence 71-99, not blank
    - max_votes 3-4（低一致度）→ confidence 40-70, blank
    - 候选 3-6 → 封顶 75
    - human/auto 冲突且 human 票少 → 降 10 分

    Args:
        total_candidates: 实际参与投票的候选数。
        vote_counts: 标签 -> 票数映射。
        k: 配置的 K 值。
        top1_rrf: Top-1 候选的 RRF 分数。
        min_rrf_score: RRF 分数最低阈值。
        has_human_auto_conflict: winning_label 中是否同时有 human 和 auto。
        human_count: winning_label 中 human 票数。
        auto_count: winning_label 中 auto 票数。

    Returns:
        (confidence: 0-99, is_blank: bool)
    """
    # 前置守卫
    if total_candidates < 3 or top1_rrf < min_rrf_score:
        return 0, True

    if not vote_counts:
        return 0, True

    max_votes = max(vote_counts.values())
    top_labels = [lb for lb, cnt in vote_counts.items() if cnt == max_votes]

    # 并列 → blank, confidence 45
    if len(top_labels) > 1:
        return 45, True

    # 高一致度阈值：≥ 5/7 * total（向上取整）
    # 对于 total=7: threshold=5; total=5: threshold=4(ceil(25/7)=4); total=3: threshold=3
    import math
    high_threshold = math.ceil(_HIGH_AGREE_THRESHOLD / k * total_candidates)
    # 确保阈值至少为 3（避免极小样本误判）
    high_threshold = max(high_threshold, 3)

    if max_votes >= high_threshold:
        # 高一致度：71-99，线性映射 [high_threshold, total] → [71, 99]
        span = total_candidates - high_threshold
        if span <= 0:
            raw_conf = 99
        else:
            raw_conf = 71 + int((max_votes - high_threshold) / span * 28)
        is_blank = False
    else:
        # 低一致度：40-70，blank
        # 线性映射 [1, high_threshold-1] → [40, 70]
        denom = max(high_threshold - 1, 1)
        raw_conf = 40 + int((max_votes - 1) / denom * 30)
        raw_conf = min(raw_conf, 70)
        is_blank = True

    # 候选 3-6 → 封顶 75
    if total_candidates < 7:
        raw_conf = min(raw_conf, _SMALL_SAMPLE_CAP)
        if raw_conf < 71:
            is_blank = True

    # human/auto 冲突且 human 票少 → 降 10 分
    if has_human_auto_conflict and human_count < auto_count:
        raw_conf = max(0, raw_conf - _CONFLICT_PENALTY)
        if raw_conf < 71:
            is_blank = True

    confidence = max(0, min(99, raw_conf))
    logger.debug(
        "置信度计算: total=%d max_votes=%d high_threshold=%d conf=%d blank=%s",
        total_candidates, max_votes, high_threshold, confidence, is_blank,
    )
    return confidence, is_blank

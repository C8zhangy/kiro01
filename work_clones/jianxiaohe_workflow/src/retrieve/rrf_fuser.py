"""src/retrieve/rrf_fuser.py — RRF 融合模块"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

K: int = 60  # RRF 常数，原始论文推荐值


@dataclass(frozen=True)
class RetrievalHit:
    """单条召回结果（共享类型，若已定义则复用）。"""

    sample_id: str
    score: float


@dataclass(frozen=True)
class ChannelTrace:
    """单通道 trace 信息。"""

    channel: str  # "bm25" | "entity" | "periodic"
    top1_rank: int  # 该通道 Top-1 在融合后的全局 rank（1-based）
    top1_score: float  # 该通道 Top-1 的 RRF 融合分
    neighbor_sample_ids: tuple[str, ...]  # 该通道 Top-3 的 sample_id


@dataclass(frozen=True)
class RRFResult:
    """RRF 融合输出。"""

    candidates: list[RetrievalHit]  # 融合后 Top-30，按 score 降序
    traces: list[ChannelTrace]  # 各通道 trace（≤3 条）


def fuse_rrf(
    channels: dict[str, list[RetrievalHit]],
    top_n: int = 30,
) -> RRFResult:
    """
    将多通道召回结果做 RRF 融合。

    Args:
        channels: 通道名 -> 该通道的召回列表（按原始 score 降序）。
                  允许某通道为空列表。
        top_n: 融合后返回的候选数量上限。

    Returns:
        RRFResult 包含融合排序结果与 trace。
    """
    # 累加各通道 RRF 分数：score(x) = Σ 1/(K + rank_i(x))
    rrf_scores: dict[str, float] = {}
    for hits in channels.values():
        for rank_0, hit in enumerate(hits):
            rrf_scores[hit.sample_id] = (
                rrf_scores.get(hit.sample_id, 0.0) + 1.0 / (K + rank_0 + 1)
            )

    # 按 RRF 分数降序排列，稳定排序保证并列时顺序一致
    sorted_ids = sorted(rrf_scores, key=lambda sid: rrf_scores[sid], reverse=True)
    candidates = [
        RetrievalHit(sample_id=sid, score=rrf_scores[sid])
        for sid in sorted_ids[:top_n]
    ]

    # 构建全局 rank 索引（1-based）
    global_rank: dict[str, int] = {sid: i + 1 for i, sid in enumerate(sorted_ids)}

    # 生成各非空通道 trace
    traces: list[ChannelTrace] = []
    for channel, hits in channels.items():
        if not hits:
            continue
        top1_sid = hits[0].sample_id
        traces.append(
            ChannelTrace(
                channel=channel,
                top1_rank=global_rank[top1_sid],
                top1_score=rrf_scores[top1_sid],
                neighbor_sample_ids=tuple(h.sample_id for h in hits[:3]),
            )
        )

    return RRFResult(candidates=candidates, traces=traces)

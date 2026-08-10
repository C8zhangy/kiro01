# 任务卡：3.3-rrf RRF融合
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 00:49:57 | 版本：3.3-rrf-v1
> 对应：docs/dev-steps 步骤 3.3

## 1. 任务范围

**做什么**：
- 实现 `src/retrieve/rrf_fuser.py`，将 BM25、实体、周期三路召回结果用 RRF 公式融合
- RRF 公式：score(x) = Σ 1/(60 + rank_i(x))
- 输出融合后 Top-30 候选列表
- 记录 trace：每通道 Top-1 rank/score + Top-3 邻居 sample_id

**不做什么**：
- 不修改三路 retriever 的实现
- 不负责调用三路 retriever（由上层编排调用本模块）

## 2. 依赖检查

| 依赖步骤 | 模块 | 需要的接口签名 |
|----------|------|---------------|
| 3.1 | bm25_retriever | `retrieve(query: str, subject_kind: SubjectKind, top_k: int = 50) -> list[RetrievalHit]` |
| 3.2a | entity_retriever | `retrieve(counterparty_hash: str, org_mentions: list[str], subject_kind: SubjectKind, top_k: int = 50) -> list[RetrievalHit]` |
| 3.2b | periodic_retriever | `retrieve(account_no: str, counterparty_hash: str, subject_kind: SubjectKind, top_k: int = 50) -> list[RetrievalHit]` |

共享类型假设：各 retriever 返回 `list[RetrievalHit]`，其中 `RetrievalHit` 含 `sample_id: str` 和 `score: float`，列表按 score 降序排列（rank 由位置隐含）。

## 3. 接口契约

```python
"""src/retrieve/rrf_fuser.py — RRF 融合模块"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Sequence

@dataclass(frozen=True)
class RetrievalHit:
    """单条召回结果（共享类型，若已定义则复用）。"""
    sample_id: str
    score: float

@dataclass(frozen=True)
class ChannelTrace:
    """单通道 trace 信息。"""
    channel: str          # "bm25" | "entity" | "periodic"
    top1_rank: int        # 该通道 Top-1 在融合后的全局 rank（1-based）
    top1_score: float     # 该通道 Top-1 的 RRF 融合分
    neighbor_sample_ids: tuple[str, ...]  # 该通道 Top-3 的 sample_id

@dataclass(frozen=True)
class RRFResult:
    """RRF 融合输出。"""
    candidates: list[RetrievalHit]       # 融合后 Top-30，按 score 降序
    traces: list[ChannelTrace]           # 各通道 trace（≤3 条）

K: int = 60  # RRF 常数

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
    ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| RRF 常数 K | 60 | 原始论文推荐值，FR-RETRIEVE-05 明确要求 | 不可改为可配置以免引入调参复杂度 |
| 空通道处理 | 跳过，不贡献分数 | 避免除零或 KeyError | 需确保空 list 不产生 trace |
| rank 来源 | 列表位置（0-based → rank=index+1） | 三路 retriever 已按 score 降序排列 | 若存在并列 score 需保持稳定排序 |
| trace 范围 | 仅非空通道生成 trace | 空通道无 Top-1 无意义 | traces 列表长度 0~3 |

## 5. 验收标准

- [ ] `fuse_rrf` 接收 3 路结果，同一 sample_id 多通道出现时 RRF 分数正确累加
- [ ] 输出按 RRF 分数降序，截取 Top-30
- [ ] 单通道为空列表时不报错，其余通道正常融合
- [ ] 三通道全空时返回空 candidates 和空 traces
- [ ] ChannelTrace 正确记录每个非空通道的 top1_rank、top1_score、neighbor_sample_ids
- [ ] neighbor_sample_ids 取该通道原始列表前 3 个 sample_id（不足 3 个按实际）
- [ ] K=60 为模块常量，公式 score = Σ 1/(K + rank_i)
- [ ] 无外部依赖（纯标准库 + dataclasses）
- [ ] 模块可独立 import 无副作用

## 6. 测试要点

- 三路各 10 条无交集 → 输出 30 条，分数均为 1/(60+rank)
- 三路完全相同 sample_id → 输出条数 ≤ 原单路条数，分数为三倍单路分
- 某一路为空 → 融合结果仅含其余两路
- 三路全空 → 返回空 RRFResult
- 两路含同一 sample 但 rank 不同 → 验证累加正确性
- Top-30 截断：总候选 >30 时只返回前 30
- trace 中 top1_rank 反映融合后全局排名而非通道内排名
- neighbor_sample_ids 不足 3 条时按实际长度返回

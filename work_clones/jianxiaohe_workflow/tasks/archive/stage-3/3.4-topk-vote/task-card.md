# 任务卡：3.4-topk-vote Top-K投票与信息提炼
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 00:53:49 | 版本：3.4-topk-vote-v1
> 对应：docs/dev-steps/stage-3-retrieval.md 步骤 3.4

---

## 1. 任务范围

**做什么**：
- `src/retrieve/topk_voter.py`：从 RRF 融合 Top-K 候选中投票决策标签，实现 §6.6.1 边界决策表全部 7 种情况
- `src/decision/info_extractor.py`：参考 Top-1 邻居推断当前行应提取的交易信息，三级 fallback
- `src/decision/confidence_policy.py`：置信度计算策略封装
- `src/decision/trace_builder.py`：摘要 trace 构建（行号/层级/置信度/标签/Top-K ID）

**不做什么**：
- 不修改 rrf_fuser / 三路检索模块
- 不实现写回 Excel 或 UI 展示
- 不处理批量流水线编排

---

## 2. 依赖检查

| 依赖步骤 | 提供接口 | 签名 |
|----------|----------|------|
| 3.3 rrf_fuser | RRF 融合输出 | `fuse_rrf(channels: dict[str, list[RetrievalHit]], top_n: int = 30) -> RRFResult` |
| 3.3 RRFResult | 候选列表+trace | `RRFResult.candidates: list[RetrievalHit]`; `RRFResult.traces: list[ChannelTrace]` |
| 2.3 feature_row | 行特征 | `FeatureRow(freetext_concat, entity_hits, counterparty_hash, amount_bucket, net_amount_log, cell_types)` |
| 1.3 sqlite_schema | samples 表 | 含 `label_type`, `label_info`, `label_source`, `counterparty_name`, `freetext_concat` 等字段 |
| 1.1 config_loader | 配置读取 | `settings.toml` → `[retrieval]` 节下新增 topk / min_rrf_score 配置项 |

---

## 3. 接口契约

```python
# === src/retrieve/topk_voter.py ===

from __future__ import annotations
from dataclasses import dataclass
from typing import Sequence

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
    k: int = 7,
    min_rrf_score: float = 0.01,
) -> VoteResult:
    """对 Top-K 候选执行投票决策，返回标签与置信度。"""
    ...


# === src/decision/info_extractor.py ===

def extract_info(
    top1_neighbor: CandidateSample | None,
    current_counterparty_name: str | None,
    current_freetext: str,
    current_entity_hits: list[str],
) -> str | None:
    """
    根据 Top-1 邻居的 label_info 推断当前行应提取的交易信息。
    绝不照抄邻居值。邻居信息为空时返回 None。
    """
    ...


# === src/decision/confidence_policy.py ===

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

    Returns:
        (confidence: 0-99, is_blank: bool)
    """
    ...


# === src/decision/trace_builder.py ===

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
    vote_result: VoteResult,
    used_candidates: Sequence[CandidateSample],
) -> DecisionTrace:
    """构建单行决策 trace 摘要（HR-3）。"""
    ...
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| K 值来源 | settings.toml `[retrieval].topk` 默认 7 | 可运营调整，无需改代码 | 配置缺失时必须 fallback 到 7 |
| 置信度单独模块 | confidence_policy.py 独立 | 边界表复杂需独立测试 | 不能将投票逻辑混入 |
| human/auto 冲突处理 | human 优先，human 票少时降 10 分 | PRD §6.6.1 明确规定 | 降分后可能跌入 blank 区间需正确判定 |
| info_extractor 禁止照抄 | 仅参考邻居"类型"→从当前行数据提取 | FR-INFO-02 硬约束 | 容易误实现为直接复制 label_info |
| CandidateSample 数据源 | 投票前从 DB 批量查 label 字段 | RRFResult 只含 id/score，需补全 | 批量 IN 查询避免 N+1 |

---

## 5. 验收标准

- [ ] `vote_topk` 覆盖边界决策表全部 7 种情况：
  - [ ] 候选 < 3 → 留空, confidence 0-39
  - [ ] 候选 3-6 → 按实际数计算, 封顶 75
  - [ ] Top-1 RRF < min_rrf_score → 留空
  - [ ] 标签并列 → 留空, confidence 40-55
  - [ ] human vs auto 冲突 → human 优先; human 票少降 10
  - [ ] ≥ 5/7 一致 → confidence 71-99
  - [ ] 3-4/7 一致 → confidence 40-70, 留空
- [ ] `extract_info` 三级 fallback 正确执行，从不照抄邻居值
- [ ] 邻居 label_info 为空时当前行也留空
- [ ] `compute_confidence` 输出范围 0-99，与 PRD §8.2 一致
- [ ] `build_trace` 输出含 row_index / level / confidence / label / topk_ids
- [ ] settings.toml 缺少 topk 配置时使用默认值 7
- [ ] `src/decision/` 包含 `__init__.py`

---

## 6. 测试要点

- 候选为空列表 → 留空, confidence=0
- 候选恰好 2 条 → 留空, confidence ≤ 39
- 候选 5 条全标签一致 → 不留空, confidence ≥ 71
- 候选 7 条中 4 human "工资" + 3 auto "转账" → human 优先, 返回"工资"
- 候选 7 条中 2 human + 5 auto 同标签 → 不冲突, confidence 高
- Top-1 RRF 分数低于阈值 → 强制留空
- 标签 3:3:1 三方并列 → 留空, confidence 40-55
- info_extractor: 邻居 label_info="张三" → 不返回"张三"，返回当前行 counterparty_name
- info_extractor: 邻居 label_info=None → 返回 None
- trace 输出结构完整性校验

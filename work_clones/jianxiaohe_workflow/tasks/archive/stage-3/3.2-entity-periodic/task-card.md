# 任务卡：3.2-entity-periodic 实体召回与周期召回通道
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 00:45:19 | 版本：3.2-entity-periodic-v1
> 对应：docs/dev-steps 步骤 3.2

## 1. 任务范围

**做什么**：
- 实现 `src/retrieve/entity_retriever.py`：输入 counterparty_hash + org_mentions → 查 entity_dict / samples 表 → Top-30，户类硬隔离
- 实现 `src/retrieve/periodic_retriever.py`：输入 (account_no, counterparty_hash) → 查 periodic_cache 历史匹配 → Top-30，户类硬隔离
- 两通道 label_source='auto' 结果权重乘 0.7

**不做什么**：
- 不修改 entity_dict / periodic_cache / samples 表结构
- 不实现 RRF 融合逻辑（步骤 3.3）
- 不修改 entity_extractor.py 或 periodic_analyzer.py 的写入逻辑

## 2. 依赖检查

| 依赖步骤 | 提供内容 | 接口/产物 |
|----------|----------|-----------|
| 3.1 bm25_retriever | 共享 samples 表查询模式、BM25Hit dataclass 参考 | `BM25Hit` 结构参考 |
| 2.4 storage_init | 数据库文件就绪，WAL 模式 | `get_db_path() -> Path` |
| 2.3 sqlite_schema | entity_dict 表、periodic_cache 表、samples 表已建立 | 表 schema |
| 1.3 config_loader | 配置对象 | `AppConfig` |

## 3. 接口契约

```python
# src/retrieve/entity_retriever.py
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import List

_AUTO_SCORE_FACTOR = 0.7

@dataclass(frozen=True)
class EntityHit:
    """单条实体通道召回结果。"""
    sample_id: int
    rank: int
    score: float
    label_source: str  # 'human' | 'auto'
    match_type: str    # 'counterparty' | 'org_mention'


class EntityRetriever:
    """实体召回通道：通过 counterparty_hash 和 org_mentions 匹配历史样本。"""

    def __init__(self, db_path: Path, conn: sqlite3.Connection | None = None) -> None:
        """初始化，接受可选连接（测试用）。"""
        ...

    def query(
        self,
        counterparty_hash: str,
        org_mentions: List[str],
        subject_kind: str,
        top_k: int = 30,
    ) -> List[EntityHit]:
        """
        实体召回。
        - counterparty_hash 为空且 org_mentions 为空时返回空列表
        - 户类硬隔离：仅返回 subject_kind 匹配的样本
        - label_source='auto' 的结果 score 乘 0.7
        - counterparty_hash 精确匹配优先于 org_mention 匹配
        """
        ...

    def _query_by_counterparty(
        self, counterparty_hash: str, subject_kind: str
    ) -> list[tuple[int, str]]:
        """按 counterparty_hash 查 samples 表，返回 (sample_id, label_source)。"""
        ...

    def _query_by_org_mentions(
        self, org_mentions: List[str], subject_kind: str
    ) -> list[tuple[int, str]]:
        """按 org_mentions 查 entity_dict JOIN samples，返回 (sample_id, label_source)。"""
        ...
```

```python
# src/retrieve/periodic_retriever.py
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import List

_AUTO_SCORE_FACTOR = 0.7

@dataclass(frozen=True)
class PeriodicHit:
    """单条周期通道召回结果。"""
    sample_id: int
    rank: int
    score: float
    label_source: str  # 'human' | 'auto'


class PeriodicRetriever:
    """周期召回通道：通过 (account_no, counterparty_hash) 查历史周期匹配。"""

    def __init__(self, db_path: Path, conn: sqlite3.Connection | None = None) -> None:
        """初始化，接受可选连接（测试用）。"""
        ...

    def query(
        self,
        account_no: str,
        counterparty_hash: str,
        subject_kind: str,
        top_k: int = 30,
    ) -> List[PeriodicHit]:
        """
        周期召回。
        - account_no 或 counterparty_hash 为空时返回空列表
        - 查 periodic_cache 获取匹配的 (account_no, counterparty_hash) 对
        - 再查 samples 表获取同 counterparty_hash 的历史样本
        - 户类硬隔离：仅返回 subject_kind 匹配的样本
        - label_source='auto' 的结果 score 乘 0.7
        - 按 count_90d 降序排序作为相关性分数
        """
        ...

    def _lookup_periodic_cache(
        self, account_no: str, counterparty_hash: str
    ) -> tuple[int, float] | None:
        """查 periodic_cache，返回 (count_90d, interval_days_median) 或 None。"""
        ...

    def _fetch_samples_by_counterparty(
        self, counterparty_hash: str, subject_kind: str, top_k: int
    ) -> list[tuple[int, str]]:
        """查 samples 表获取同 counterparty_hash + subject_kind 的样本。"""
        ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 实体匹配策略 | counterparty_hash 精确匹配 + entity_dict.entity_name IN org_mentions | 两路合并去重，精确优先 | org_mentions 可能很长，需限制 IN 参数数量 |
| 周期通道触发条件 | periodic_cache 有记录才继续查 samples | 无周期记录说明无历史规律，跳过节省查询 | cache 可能过期，依赖 periodic_analyzer 定期刷新 |
| 评分方式-实体 | counterparty 命中=1.0，org_mention 命中=0.8，去重取最高 | 精确对手方匹配优先于组织名模糊匹配 | 同 sample 可能两路均命中，需去重 |
| 评分方式-周期 | count_90d 作为基础分归一化 | 出现次数越多周期越稳定，相关性越高 | count_90d=0 时不应出现在 cache 中 |
| 户类隔离实现 | SQL WHERE subject_kind = ? | 与 BM25 通道一致 | entity_dict 无 subject_kind 列，需 JOIN samples |

## 5. 验收标准

- [ ] `EntityRetriever.query("", [], "personal")` 返回空列表，无异常
- [ ] 同对手方 counterparty_hash 出现 3+ 次时实体通道能召回对应样本（S-7）
- [ ] org_mentions 命中 entity_dict 时能召回关联样本
- [ ] counterparty 匹配的 score 高于 org_mention 匹配
- [ ] 实体通道 personal 查询不返回 corporate 样本
- [ ] 实体通道 label_source='auto' 的 score 已乘 0.7
- [ ] `PeriodicRetriever.query("", "", "personal")` 返回空列表，无异常
- [ ] 周期通道能识别同 (account_no, counterparty_hash) 的历史记录
- [ ] periodic_cache 无匹配时周期通道返回空列表
- [ ] 周期通道 personal 查询不返回 corporate 样本
- [ ] 周期通道 label_source='auto' 的 score 已乘 0.7
- [ ] 两通道 top_k=30 时最多返回 30 条
- [ ] 两通道无样本时返回空列表不报错

## 6. 测试要点

- counterparty_hash 为空 + org_mentions 为空 → 实体通道返回 []
- 插入 3 条同 counterparty_hash 样本后实体通道能全部召回
- org_mentions 含 entity_dict 中已有的 entity_name 时命中
- 同 sample_id 被两路匹配时去重保留最高分
- periodic_cache 存在 (account_no, counterparty_hash) 记录时周期通道召回对应样本
- periodic_cache 无记录时返回 []
- subject_kind 不匹配时两通道均返回空
- auto 样本分数 = 原始分数 × 0.7
- top_k 边界：库中不足 30 条时返回实际条数
- SQL 特殊字符输入不导致异常

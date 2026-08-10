# 任务卡：6.1-pipeline 全流程Pipeline串联
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 06:29:36 | 版本：6.1-pipeline-v1
> 对应：docs/dev-steps 步骤 6.1

## 1. 任务范围

**做什么**：
- 实现 `src/decision/decision_pipeline.py`，串联完整决策链：特征生成→三路检索→RRF→Top-K→输出
- 冷启动处理：0样本时全留空，置信度=0
- 空文本行跳过召回、同freetext指纹缓存、批量查询优化、游标yield
- 分类打标总结日志输出（置信度分布+标签分布）
- task_history / decision_log 写入
- 样本入库完整流程串联：选文件→识别→校验→逐行读取→去重→特征→入库→索引更新→归档

**不做什么**：
- 不修改已有检索器/投票器/去重引擎内部逻辑
- 不涉及UI层调用接入（由task_orchestrator负责）

## 2. 依赖检查

| 依赖步骤 | 模块 | 需要的接口签名 |
|-----------|------|----------------|
| 3.4 | feature_row | `build_feature_row(row_data, col_map, subject_kind, account_no) -> FeatureRow` |
| 4.1 | bm25_retriever | `BM25Retriever.query(freetext, subject_kind, limit) -> list[RetrievalHit]` |
| 4.2 | entity_retriever | `EntityRetriever.query(counterparty_hash, org_mentions, subject_kind, limit) -> list[RetrievalHit]` |
| 4.3 | periodic_retriever | `PeriodicRetriever.query(account_no, counterparty_hash, subject_kind, limit) -> list[RetrievalHit]` |
| 5.4 | topk_voter | `vote_topk(candidates, k) -> VoteResult` |
| 已有 | rrf_fuser | `fuse_rrf(channel_results, k, top_n) -> list[FusedHit]` |
| 已有 | confidence_policy | `compute_confidence(vote_result, channel_trace) -> int` |
| 已有 | info_extractor | `extract_info(feature_row, vote_result) -> str` |
| 已有 | trace_builder | `build_trace(row_index, vote_result, confidence, channel_trace) -> DecisionTrace` |
| 已有 | dedup_engine | `ingest_samples(conn, rows, batch_id) -> IntakeResult` |
| 已有 | repo_task_history | `create_task(conn, ...) -> str` / `finish_task(conn, task_id, ...)` |
| 已有 | repo_decision_log | `insert_decision(conn, ...)` |

## 3. 接口契约

```python
# src/decision/decision_pipeline.py

from dataclasses import dataclass
from typing import Generator, Optional
import sqlite3

from src.feature.feature_row import FeatureRow
from src.retrieve.rrf_fuser import FusedHit, ChannelTrace
from src.retrieve.topk_voter import VoteResult
from src.decision.trace_builder import DecisionTrace


@dataclass(frozen=True)
class RowDecision:
    """单行决策结果。"""
    row_index: int
    label: str          # 空串表示留空
    confidence: int     # 0-99
    is_blank: bool
    info: str
    trace: DecisionTrace


@dataclass(frozen=True)
class ClassifySummary:
    """分类打标总结。"""
    total_rows: int
    labeled_count: int
    blank_count: int
    confidence_distribution: dict[str, int]   # {"high": n, "medium": n, "low": n}
    label_distribution: dict[str, int]        # {label: count}


def run_classify_pipeline(
    conn: sqlite3.Connection,
    rows: list[dict],
    col_map: dict,
    subject_kind: str,
    account_no: str,
    task_id: str,
) -> Generator[RowDecision, None, ClassifySummary]:
    """
    分类打标全流程Pipeline。逐行yield RowDecision，return ClassifySummary。
    冷启动(0样本)：全部留空，confidence=0。
    空freetext行：直接留空不进召回。
    同freetext指纹：缓存检索结果复用。
    """
    ...


def run_intake_pipeline(
    conn: sqlite3.Connection,
    rows: list[dict],
    col_map: dict,
    subject_kind: str,
    account_no: str,
    task_id: str,
    source_file: str,
) -> "IntakeResult":
    """
    样本入库全流程：逐行读取→特征→去重→入库→索引更新。
    完成后rebuild检索索引。写入task_history。
    """
    ...


def _is_cold_start(conn: sqlite3.Connection) -> bool:
    """检查samples表是否为空。"""
    ...


def _build_freetext_cache_key(feature: FeatureRow) -> str:
    """基于freetext内容生成缓存键。"""
    ...


def _write_summary_log(summary: ClassifySummary, task_id: str) -> None:
    """输出分类打标总结日志：基本信息+置信度分布+标签分布。"""
    ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| Pipeline输出方式 | Generator yield + return Summary | 大结果集不攒内存，符合FR-SEC-04游标要求 | 调用方需用`sent = yield`或遍历后取`.value` |
| 冷启动判定时机 | Pipeline入口一次性判定 | 避免逐行查库；入库流程中途不会改变冷启动状态 | 入库后需手动标记非冷启动（下次任务生效） |
| freetext缓存粒度 | freetext原文hash作key | 同文本命中率高，节省三路检索开销 | 缓存仅pipeline内生命周期，不跨任务持久化 |
| 批量查询 | 分批collect freetext→批量jieba分词 | 减少jieba锁竞争，NFR-PERF-02 | 批大小需可配，默认64行 |
| 索引更新时机 | intake完成后统一rebuild | 避免逐条rebuild的O(n²)开销 | rebuild期间不可并发查询（单进程保证） |

## 5. 验收标准

- [ ] 冷启动(0样本)：run_classify_pipeline不崩溃，所有行is_blank=True，confidence=0
- [ ] 冷启动后原表MD5不变（未写入任何内容到源文件）
- [ ] 闭环：run_intake_pipeline入库样本后，run_classify_pipeline对同类文本能命中
- [ ] 空freetext行：直接产出is_blank=True，不触发任何retriever.query调用
- [ ] 同freetext指纹：第二次命中缓存，retriever.query调用次数不增加
- [ ] Generator yield逐行产出，内存不随行数线性增长
- [ ] task_history：每文件任务有create_task+finish_task完整记录
- [ ] decision_log：每行决策append-only写入，可按task_id查回
- [ ] 总结日志包含：total_rows/labeled_count/blank_count/置信度分布/标签分布
- [ ] intake流程：去重键冲突时走revision覆盖，不重复插入
- [ ] intake完成后bm25/entity索引已rebuild

## 6. 测试要点

- 0样本冷启动→全留空，confidence全0
- 1条样本入库后→相同文本打标能命中，confidence>0
- 空freetext行不进召回，直接留空
- 100行中50行相同freetext→retriever仅调用一次（缓存命中）
- 大批量(1000行)内存峰值不超过单行×常数倍
- intake重复样本→revision_log有记录，samples表无重复
- task_history finish_task含正确的labeled_count/blank_count
- decision_log行数 == 总数据行数
- 三路检索结果正确流入RRF→Top-K→VoteResult→RowDecision
- cancel中断后无残留.tmp文件

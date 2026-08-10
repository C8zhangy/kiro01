【修复任务】6.1-pipeline

你是执行者。审计员拒绝了你的产出，请按以下要求修复。

## 修复规则
- 只修复审计指出的问题，不扩大范围
- 修复后必须重新运行测试
- 修复后更新 self-check.md
- 文件 ≤ 300 行 | 函数 ≤ 50 行

## 原任务卡（目标参考）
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


## 审计拒绝意见（必须全部修复）
# 审计报告：6.1-pipeline 全流程Pipeline串联
> 审计员：codebuddy-glm-5.1 | 时间：2026-05-24 07:30:00
> 任务卡版本：6.1-pipeline-v1 | 结论：CONDITIONAL_PASS | REJECT累计：0

## 1. 验收清单验证

| # | 验收项 | 结果 | 证据 |
|---|--------|------|------|
| 1 | 冷启动(0样本)：run_classify_pipeline不崩溃，所有行is_blank=True，confidence=0 | PASS | test_cold_start_all_blank 通过；代码 L172-181 cold分支走 _make_blank_decision |
| 2 | 冷启动后原表MD5不变（未写入任何内容到源文件） | PASS | test_cold_start_no_source_modification 通过；classify路径不写samples表 |
| 3 | 闭环：intake入库后，classify对同类文本能命中 | PASS | test_intake_then_classify_hits 通过；confidence>0, label非空 |
| 4 | 空freetext行：直接is_blank=True，不触发retriever.query | PASS | test_empty_freetext_no_retriever_call 通过；代码 L180 空freetext短路 |
| 5 | 同freetext指纹：第二次命中缓存，retriever.query调用次数不增加 | PASS | test_cache_hit_reduces_retriever_calls 通过；bm25.query.call_count==1 |
| 6 | Generator yield逐行产出，内存不随行数线性增长 | PASS | test_generator_yields_row_by_row 通过；Generator模式实现 |
| 7 | task_history：每文件任务有create_task+finish_task完整记录 | PASS | test_intake_creates_task_history 通过；create_intake_task+finish_intake_task |
| 8 | decision_log：每行决策append-only写入，可按task_id查回 | PASS | test_decision_log_count_equals_rows 通过；7行→7条decision_log |
| 9 | 总结日志包含：total_rows/labeled_count/blank_count/置信度分布/标签分布 | PASS | test_summary_fields 通过；ClassifySummary含全部字段 |
| 10 | intake流程：去重键冲突时走revision覆盖，不重复插入 | PASS | test_duplicate_rows_no_double_insert + test_revision_log_on_overwrite 通过 |
| 11 | intake完成后bm25/entity索引已rebuild | PARTIAL | bm25_rebuild_index 在 bm25_retriever 不为None时调用；entity/periodic 无独立索引，设计合理。但测试中 bm25 rebuild 未被直接验证（mock场景无rebuild断言） |

## 2. 接口一致性

| 接口 | 任务卡签名 | 实际签名 | 一致性 |
|------|-----------|---------|--------|
| `run_classify_pipeline` | `(conn, rows, col_map, subject_kind, account_no, task_id)` | `(conn, rows, col_map, subject_kind, account_no, task_id, *, bm25_retriever=None, entity_retriever=None, periodic_retriever=None)` | **偏离**：增加3个可选retriever kwarg（依赖注入，默认None，调用方可忽略） |
| `run_intake_pipeline` | `(conn, rows, col_map, subject_kind, account_no, task_id, source_file)` | `(conn, rows, col_map, subject_kind, account_no, task_id, source_file, *, bm25_retriever=None, entity_extractor=None)` | **偏离**：增加2个可选kwarg |
| `_is_cold_start` | `(conn) -> bool` | `(conn) -> bool` | 一致（实现在_pipeline_helpers.py） |
| `_build_freetext_cache_key` | `(feature: FeatureRow) -> str` | `(feature: FeatureRow) -> str` | 一致 |
| `_write_summary_log` | `(summary, task_id) -> None` | `(summary: ClassifySummary, task_id: str) -> None` | 一致 |
| `build_feature_row` (依赖) | `(row_data, col_map, subject_kind, account_no) -> FeatureRow` | 不存在于feature_row.py；等价实现`build_feature`在_pipeline_helpers.py | **偏离**：函数名不同，位置不同 |
| `BM25Retriever.query` | `(freetext, subject_kind, limit)` | `(freetext_concat, subject_kind, top_k=30)` | **偏离**：参数名不同（freetext→freetext_concat, limit→top_k），语义一致 |
| `EntityRetriever.query` | `(counterparty_hash, org_mentions, subject_kind, limit)` | `(counterparty_hash, org_mentions, subject_kind, top_k=30)` | **偏离**：limit→top_k |
| `PeriodicRetriever.query` | `(account_no, counterparty_hash, subject_kind, limit)` | `(account_no, counterparty_hash, subject_kind, top_k=30)` | **偏离**：limit→top_k |
| `vote_topk` | `(candidates, k) -> VoteResult` | `(candidates, k=7, min_rrf_score=0.01) -> VoteResult` | **偏离**：增加min_rrf_score默认参数 |
| `fuse_rrf` | `(channel_results, k, top_n)` | `(channels, top_n=30) -> RRFResult` | **偏离**：参数名不同，返回RRFResult而非list[FusedHit] |
| `repo_task_history.create_task` | `(conn, ...) -> str` | `(conn, import_batch_id, source_file, task_type) -> int` | **偏离**：返回int非str；参数不同；pipeline未直接调用，而是在_task_history_helpers.py中封装 |
| `FusedHit` | 任务卡依赖中有 | 不存在，实际为`RetrievalHit` | **偏离**：类名不一致 |
| `RowDecision.trace` 字段类型 | `DecisionTrace` | `DecisionTrace` | 一致 |
| `ClassifySummary` 字段 | 与任务卡一致 | 与任务卡一致 | 一致 |
| `RowDecision` 字段 | 与任务卡一致 | 与任务卡一致 | 一致 |

**说明**：大部分偏离属于自检报告已声明的"依赖注入kwarg"和"build_feature等价替代"。任务卡中部分接口签名（如limit→top_k、FusedHit→RetrievalHit）属于任务卡与实际已实现模块之间的历史差异，非本轮引入。

## 3. 决策实现验证

| 决策 | 选择 | 实现验证 |
|------|------|---------|
| Pipeline输出方式 | Generator yield + return Summary | **已实现**：run_classify_pipeline 返回 `Generator[RowDecision, None, ClassifySummary]`，逐行yield，末尾return summary |
| 冷启动判定时机 | Pipeline入口一次性判定 | **已实现**：L172 `cold = _is_cold_start(conn)`，一次性判定 |
| freetext缓存粒度 | freetext原文hash作key | **已实现**：`hashlib.sha256(freetext_concat.encode()).hexdigest()[:16]`，pipeline内cache字典 |
| 批量查询 | 分批collect freetext→批量jieba分词 | **未实现**：G4技术债务，自检报告已声明延后 |
| 索引更新时机 | intake完成后统一rebuild | **已实现**：L244-250 intake完成后调用bm25_retriever.rebuild_index(conn) |

## 4. 代码质量

### 4.1 文件行数

| 文件 | 行数 | 限值 | 合规 |
|------|------|------|------|
| decision_pipeline.py | 261 | 300 | PASS |
| _pipeline_helpers.py | 257 | 300 | PASS |
| _task_history_helpers.py | 112 | 300 | PASS |

### 4.2 函数行数

| 函数 | 行数 | 限值 | 合规 |
|------|------|------|------|
| run_classify_pipeline | 48 | 50 | PASS |
| retrieve_and_fuse | 47 | 50 | PASS |
| build_feature | 42 | 50 | PASS |
| run_intake_pipeline | 42 | 50 | PASS |
| 其他所有函数 | ≤38 | 50 | PASS |

### 4.3 类型注解 / docstring

- 所有公开函数均有类型注解和docstring
- dataclass字段均有类型注解和注释

### 4.4 裸print

- 全部3个文件无裸print，使用logging

### 4.5 吞异常

- L248 `except Exception:` 后有 `logger.exception()` + `raise`，非吞异常

### 4.6 时间戳

- `_task_history_helpers.py` 使用 `datetime.now().strftime("%Y-%m-%d %H:%M:%S")`，格式合规

## 5. 测试质量

| 维度 | 评估 |
|------|------|
| 测试覆盖 | 11个测试用例覆盖所有11项验收标准 |
| 冷启动 | 2个测试（全留空+不写源文件） |
| 空freetext | 1个测试（不调retriever） |
| 缓存命中 | 1个测试（50行同freetext→1次query） |
| 闭环 | 1个测试（intake→classify命中） |
| Generator | 1个测试（逐行yield） |
| decision_log | 1个测试（行数一致） |
| 去重/revision | 2个测试 |
| 总结 | 1个测试 |
| task_history | 1个测试 |
| 缺失测试 | 大批量内存峰值、cancel中断无残留、三路检索→RRF→Top-K全链路数据正确性 |

**不足**：
- 缺少1000行大批量内存峰值测试（验收标准第6项相关）
- 缺少cancel中断测试（测试要点最后一项）
- `test_intake_then_classify_hits` 使用mock bm25返回结果，未测试三路检索→RRF→Top-K全链路数据正确性
- intake bm25 rebuild 无断言验证

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| 是否修改已有检索器/投票器/去重引擎内部逻辑 | 未修改 |
| 是否涉及UI层调用接入 | 未涉及 |
| 是否新增了任务卡未要求的模块 | _pipeline_helpers.py / _task_history_helpers.py 为从主文件拆分的内部模块，合理 |
| 是否修改了task-card | 否 |

## 7. 问题清单

### 阻塞性（0项）

无。

### 一般性（4项）

| # | 类型 | 问题描述 | 位置 |
|---|------|---------|------|
| G1 | 接口偏离 | `build_feature_row` 任务卡列在feature_row.py但实际为`build_feature`在_pipeline_helpers.py | _pipeline_helpers.py:40 |
| G2 | 测试缺失 | 大批量(1000行)内存峰值测试缺失 | tests/test_decision_pipeline.py |
| G3 | 测试缺失 | cancel中断无残留.tmp文件测试缺失 | tests/test_decision_pipeline.py |
| G4 | 功能延后 | 批量jieba分词优化未实现（技术债务） | decision_pipeline.py |

### 改进建议（2项）

| # | 建议 |
|---|------|
| I1 | `resolve_task_history_id` 在task_id不存在时自动创建classify任务记录，语义不够清晰——classify/intake各自create更明确 |
| I2 | `run_intake_pipeline` 接收 `entity_extractor` kwarg 传入 `ingest_samples`，但任务卡未列出此依赖，建议补充文档说明 |

## 8. 结论

- 阻塞性问题：0
- 一般性问题：4（G1接口偏离已声明、G2/G3测试缺失、G4功能延后已声明）
- 结论：**CONDITIONAL_PASS**（阻塞性=0，一般性>2）
- REJECT累计：0

## 9. 修复建议

不适用（非REJECT）。技术债务建议：

1. **G2**：补充大批量内存峰值测试（可使用内存分析器或tracemalloc验证峰值不超过O(1)行）
2. **G3**：补充cancel中断测试（模拟KeyboardInterrupt，检查无.tmp残留）
3. **G4**：下个迭代实现批量jieba分词优化，在`_process_classify_row`调用前预分词

CONDITIONAL_PASS


## 当前 self-check
# 自检报告：6.1-pipeline 全流程Pipeline串联（修复版）
> 执行者：kiro-cli (Sonnet 4.6) | 时间：2026-05-24 07:10:35 | 任务卡版本：6.1-pipeline-v1 | 测试：PASSED (11/11)

## 1. 文件变更清单

| 路径 | 变更类型 |
|------|----------|
| src/decision/decision_pipeline.py | 修改（G1: 添加 task_history intake 写入；G3: 拆分超长函数） |
| src/decision/_pipeline_helpers.py | 修改（G3: 移除 task_history 函数至新文件；拆分 SampleRow 构建） |
| src/decision/_task_history_helpers.py | 新建（从 _pipeline_helpers.py 拆出 task_history 相关函数） |
| tests/test_decision_pipeline.py | 修改（新增 TestIntakeTaskHistory 测试类） |

## 2. 审计问题修复记录（本轮）

| # | 审计问题 | 修复方式 | 状态 |
|---|---------|---------|------|
| G1 | `run_intake_pipeline` 缺 create/finish task_history 写入 | 在函数入口调用 `create_intake_task(conn, source_file)` 获取 th_id，函数末尾调用 `finish_intake_task(conn, th_id, "SUCCESS", ...)` | ✅ 已修复 |
| G2 | periodic_retriever 无 rebuild | 确认 PeriodicRetriever 无 `rebuild_index` 方法（grep 验证），无需修复；添加注释说明 | ✅ 已关闭（无需修复） |
| G3 | run_classify_pipeline(112行) / run_intake_pipeline(104行) 超50行 | 提取 `_process_classify_row`、`_update_classify_stats`、`_init_classify_state`、`_build_sample_rows`、`_make_sample_row`、`_build_dedup_key_from_fields`；task_history 函数移至 `_task_history_helpers.py` | ✅ 已修复 |
| G4 | 批量jieba分词未实现 | 技术债务，下个迭代实现 | ⏭ 延后 |

## 3. 文件规格验证

| 文件 | 行数 | 最大函数行数 | 合规 |
|------|------|------------|------|
| decision_pipeline.py | 261 | 48 (run_classify_pipeline) | ✅ |
| _pipeline_helpers.py | 257 | 47 (retrieve_and_fuse) | ✅ |
| _task_history_helpers.py | 112 | 23 (write_decision_log) | ✅ |

## 4. 测试结果

| 测试 | 状态 |
|------|------|
| test_cold_start_all_blank | PASS |
| test_cold_start_no_source_modification | PASS |
| test_empty_freetext_no_retriever_call | PASS |
| test_cache_hit_reduces_retriever_calls | PASS |
| test_intake_then_classify_hits | PASS |
| test_generator_yields_row_by_row | PASS |
| test_decision_log_count_equals_rows | PASS |
| test_duplicate_rows_no_double_insert | PASS |
| test_revision_log_on_overwrite | PASS |
| test_summary_fields | PASS |
| test_intake_creates_task_history | PASS（新增） |

总计：11/11 PASSED

## 5. 偏离声明

- `build_feature_row` 在任务卡依赖表中列出，但实际不存在于 `feature_row.py`；以 `build_feature` 实现等价功能。
- `run_classify_pipeline` / `run_intake_pipeline` 增加了 retriever 关键字参数，支持依赖注入；调用方可不传（默认 None）。
- G4（批量jieba分词优化）延后：属于性能优化，不影响正确性。

## 6. 已知问题

无


## 工作目录
g:\60 AllProgram\07_监小盒

## 虚拟环境
g:\60 AllProgram\07_监小盒\.venv

## 完成标准
1. 审计中所有阻塞性问题(B-*)全部修复
2. 一般性问题(G-*)尽量修复
3. 测试全绿
4. 更新 self-check.md

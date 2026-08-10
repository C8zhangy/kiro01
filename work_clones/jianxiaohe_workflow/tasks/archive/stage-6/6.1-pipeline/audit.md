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

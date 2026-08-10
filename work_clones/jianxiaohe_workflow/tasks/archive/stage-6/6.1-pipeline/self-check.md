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

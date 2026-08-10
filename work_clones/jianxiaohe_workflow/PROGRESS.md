# 技术债务

## 2.4-kind-periodic (2026-05-24)

| # | 问题 | 文件 | 优先级 |
|---|------|------|--------|
| G1 | 周期间隔阈值25-35天比任务卡28-33天宽松，可能误判非月度周期 | src/feature/periodic_analyzer.py:13-14 | 中 |
| G2 | CV阈值_MAX_CV=1.0过于宽松，几乎无过滤效果 | src/feature/periodic_analyzer.py:15 | 中 |
| G3 | _compute_result中days_of_month收集循环冗余 | src/feature/periodic_analyzer.py:95-96 | 低 |
| G4 | day_of_month_mode实际计算的是epoch天数众数而非月份日期(1-31)众数，字段语义与值不一致 | src/feature/periodic_analyzer.py:96 | 高 |

## 4.1-sidecar-xlsx (2026-05-24)

| # | 问题 | 文件 | 优先级 |
|---|------|------|--------|
| G1 | write_sidecar_xlsx 函数体约83行，超过50行限制 | src/io_layer/sidecar_xlsx_writer.py:54-166 | 中 |
| G2 | _CF_RULES定义4元组含font_hex但_apply_confidence_conditional_format未使用font_hex，条件格式缺少字体色 | src/io_layer/sidecar_xlsx_writer.py:209-215 | 中 |
| G3 | _md5_file函数为死代码，模块内无调用 | src/io_layer/sidecar_xlsx_writer.py:227-233 | 低 |

## 4.3-dedup-intake (2026-05-24)

| # | 问题 | 文件 | 优先级 |
|---|------|------|--------|
| G1 | dedup_engine.py 335行超过300行文件限制 | src/dedup/dedup_engine.py | 中 |
| G2 | _process_one(72行)/ingest_samples(98行)超过50行函数限制 | src/dedup/dedup_engine.py:164,238 | 中 |
| G3 | _process_one/ingest_samples的bm25_retriever/entity_extractor参数缺类型注解 | src/dedup/dedup_engine.py:171-172,244-245 | 中 |
| G4 | test_fts5_index未实际验证FTS5 MATCH查询，验收标准第6项测试不充分 | tests/test_dedup_intake.py:437-442 | 中 |

## 5.4-worker (2026-05-24)

| # | 问题 | 文件 | 优先级 |
|---|------|------|--------|
| B1 | _run_queue 76行超过50行函数限制，需拆分为_process_one_file + _finalize_batch | src/pipeline/task_orchestrator.py:108-189 | 高 |
| G1 | repo_task_history.create_task/finish_task未被调用，验收标准第11项未满足 | src/pipeline/task_orchestrator.py | 高 |
| G2 | ProgressBus.emit宽泛except吞非Full异常 | src/pipeline/progress_bus.py:66-67 | 中 |
| G3 | ProgressBus.poll宽泛except吞非Empty异常 | src/pipeline/progress_bus.py:82 | 中 |
| G4 | _run_queue中per_file_q取事件except Exception过宽 | src/pipeline/task_orchestrator.py:154 | 中 |
| G5 | cancel中transition异常被宽泛catch吞掉 | src/pipeline/task_orchestrator.py:213 | 中 |
| G6 | ProgressBus._queue类型注解为Optional[object]不够精确 | src/pipeline/progress_bus.py:44 | 低 |

## 6.1-pipeline (2026-05-24) — 第3轮审计

| # | 问题 | 文件 | 优先级 |
|---|------|------|--------|
| G1 | build_feature_row任务卡列在feature_row.py但实际为build_feature在_pipeline_helpers.py | src/decision/_pipeline_helpers.py:40 | 低 |
| G2 | 大批量(1000行)内存峰值测试缺失 | tests/test_decision_pipeline.py | 中 |
| G3 | cancel中断无残留.tmp文件测试缺失 | tests/test_decision_pipeline.py | 中 |
| G4 | 批量jieba分词优化未实现（逐行处理） | src/decision/decision_pipeline.py | 中 |

## 6.3-package (2026-05-24)

| # | 问题 | 文件 | 优先级 |
|---|------|------|--------|
| G1 | `resource_path()` 未实现 — PyInstaller 打包后 `sys._MEIPASS` 路径适配缺失，资源文件加载将失败 | src/（需新建 src/bootstrap/resource_path.py） | 高 |
| G2 | `app_entry_main.py` 未集成 `ensure_single_instance()` — 打包后多开拦截不会生效 | src/app_entry_main.py:11 | 高 |
| G3 | `perf_baseline.py` 13个私有函数及 `_MemorySampler` 3个方法缺少 docstring | scripts/perf_baseline.py | 低 |

## BUG-001 (2026-05-24) — CONDITIONAL_PASS

| # | 问题 | 文件 | 优先级 |
|---|------|------|--------|
| G1 | 新增 `ensure_single_instance()` 调用超出任务卡范围，任务卡仅要求移动 import | src/app_entry_main.py:11 | 低 |
| G2 | `_logging_level` 内冗余 `import logging`（main 已导入） | src/app_entry_main.py:22 | 低 |
| G3 | except 末尾 `raise` 在 EXE 场景可能产生二次报错，可考虑 `sys.exit(1)` | src/app_entry_main.py:44 | 低 |

## BUG-004 (2026-05-24) — CONDITIONAL_PASS

| # | 问题 | 文件 | 优先级 |
|---|------|------|--------|
| G1 | 删除了10+处类/函数间空行，属于非必要格式变更 | src/ui/panel_sample_intake.py | 低 |
| G2 | `except AttributeError` 分支使用 `LOGGER.exception()` 会输出完整traceback，但该分支为预期路径（Linux无startfile），应降级为 `LOGGER.info/warning` | src/ui/panel_classify.py:168 | 中 |
| G3 | `append_log` 中 `LOGGER.info("状态：日志区追加：%s", message)` 高频场景产生冗余日志 | src/ui/main_window.py:119 | 低 |

# 代码地图

> 最后更新：2026-05-24 07:35:00
> 维护责任：审计员（PASS 时同步更新）

## 数据流总览

```
（待开发后填充）
```

## 模块职责表

| 模块 | 文件 | 职责 |
|------|------|------|
| config_loader | src/bootstrap/config_loader.py | 配置加载：读取 config.toml + settings.toml，生成默认模板，返回强类型不可变对象 |
| logging_center | src/bootstrap/logging_center.py | 日志中心：队列异步写入、按天轮转、ERROR 上下文注入、队列满丢弃最旧 |
| app_entry_main | src/app_entry_main.py | 应用入口：延迟导入，多开拦截→加载配置→打印就绪信息；顶层try/except捕获启动异常并弹窗显示完整traceback |
| sqlite_schema | src/bootstrap/sqlite_schema.py | SQLite初始化：建7张业务表(含sample_revision_log)+FTS5虚表，启用WAL，integrity_check失败抛DatabaseCorruptionError并记录error日志 |
| storage_init | src/bootstrap/storage_init.py | 存储初始化：创建00~04子目录，原子备份数据库，清理.tmp残留 |
| atomic_writer | src/bootstrap/atomic_writer.py | 原子写入器：.tmp临时文件+os.replace，异常时清理.tmp，线程安全 |
| mutex_guard | src/bootstrap/mutex_guard.py | Windows命名Mutex单例守卫：获取/释放Mutex，重复启动弹窗退出，上下文管理器协议 |
| file_lock_probe | src/bootstrap/file_lock_probe.py | 文件占用检测与磁盘空间检查：独占锁检测、InsufficientDiskSpaceError异常 |
| excel_reader | src/io_layer/excel_reader.py | Excel读取：校验.xlsx格式/行数上限/空数据，从文件名抽取姓名，返回只读Workbook |
| sheet_identifier | src/io_layer/sheet_identifier.py | 工作表识别：按分类/样本入库模式定位含*交易类型列的目标工作表（支持多sheet），定位表头和数据起始行 |
| column_identifier_types | src/io_layer/column_identifier_types.py | 列识别共享类型：ColumnRole枚举、ColumnMatch/ColumnIdentifyResult数据类、MissingRequiredColumnsError异常 |
| column_fingerprint | src/io_layer/column_fingerprint.py | 列指纹识别：通过数据采样正则推断列角色（日期/金额/账号/流水号），三路评分 |
| column_identifier | src/io_layer/column_identifier.py | 列识别与锚定：精确锚定+指纹识别+缓存覆盖，identify_columns/save_column_override/load_column_overrides |
| cell_type_probe | src/feature/cell_type_probe.py | 单元格类型推断：CellType枚举+probe_cell_type，基于正则优先级推断10种类型 |
| freetext_builder | src/feature/freetext_builder.py | 自由文本拼接：build_freetext_concat，跳过SEQUENCE/EMPTY类型，空格分隔拼接 |
| entity_extractor | src/feature/entity_extractor.py | 实体抽取：基于pyahocorasick的Aho-Corasick自动机，从samples表加载词典，支持rebuild |
| counterparty_hash | src/feature/counterparty_hash.py | 对方哈希：compute_counterparty_hash，拼接账号/卡号/名称取SHA-256前16位hex |
| amount_bucket | src/feature/amount_bucket.py | 金额桶化：bucket_amount，5档分桶+sign*log1p(abs)对数变换 |
| feature_row | src/feature/feature_row.py | 单行特征汇总：FeatureRow frozen dataclass，6字段汇总行级特征 |
| subject_kind_detector | src/feature/subject_kind_detector.py | 户类识别：SubjectKind枚举(PERSONAL/CORPORATE/UNKNOWN)，extract_subject_name姓名提取，detect_subject_kind户类判定 |
| periodic_analyzer | src/feature/periodic_analyzer.py | 周期性交易分析：PeriodicResult frozen dataclass，analyze_periodic按对手方分组计算间隔中位数/CV/日期众数判定周期性，写入periodic_cache |
| dedup_key_builder | src/dedup/dedup_key_builder.py | 去重键构建：canonicalize_field单字段规范化(金额去逗号/日期统一/空值标记)，build_dedup_key→8字段JSON→sha256 |
| bm25_retriever | src/retrieve/bm25_retriever.py | BM25检索通道：基于FTS5+jieba分词的BM25召回，户类隔离，auto降权0.7，jieba异步预加载，rebuild热替换 |
| entity_retriever | src/retrieve/entity_retriever.py | 实体召回通道：通过counterparty_hash和org_mentions匹配历史样本，counterparty优先，户类隔离，auto降权0.7 |
| periodic_retriever | src/retrieve/periodic_retriever.py | 周期召回通道：通过(account_no,counterparty_hash)查periodic_cache匹配历史周期，count_90d作相关性分，户类隔离，auto降权0.7 |
| rrf_fuser | src/retrieve/rrf_fuser.py | RRF融合模块：多通道RRF分数累加(1/(K+rank))，Top-N截取，ChannelTrace记录各通道top1全局排名 |
| topk_voter | src/retrieve/topk_voter.py | Top-K投票决策：vote_topk对Top-K候选投票，7种边界决策表，human优先，返回VoteResult(label/confidence/is_blank) |
| confidence_policy | src/decision/confidence_policy.py | 置信度计算策略：compute_confidence离散分支判定，高一致度71-99/低一致度40-70/小样本封顶75/冲突降10 |
| info_extractor | src/decision/info_extractor.py | 交易信息提炼：extract_info三级fallback(counterparty→entity_hit→freetext正则)，从不照抄邻居值 |
| trace_builder | src/decision/trace_builder.py | 决策trace构建：build_trace生成DecisionTrace摘要(row_index/level/confidence/label/topk_ids)，HR-3审计用 |
| sidecar_xlsx_writer | src/io_layer/sidecar_xlsx_writer.py | 边车xlsx写入：write_sidecar_xlsx将决策结果写入副本，灰色行跳过，已标行保留，追加置信度+依据列，CellIsRule条件格式，原子写入 |
| sidecar_json_writer | src/io_layer/sidecar_json_writer.py | JSON trace边车写入：write_sidecar_json将决策trace写入JSON文件，summary/full两种trace_level，AtomicWriter原子写入，confidence≥85时summary模式省略detail |
| dedup_engine | src/dedup/dedup_engine.py | 去重引擎与样本入库：IntakeResult/SampleRow数据类，generate_batch_id批次ID，detect_label_conflict标签冲突检测，ingest_samples核心入库(去重→revision→删老→插新→索引) |
| revision_log | src/dedup/revision_log.py | 修订日志：write_revision写入sample_revision_log，记录覆盖前完整快照及标签变更 |
| repo_samples | src/persistence/repo_samples.py | 样本表CRUD：insert_sample/get_sample_by_dedup_key/delete_sample/get_samples_by_batch |
| repo_entity_dict | src/persistence/repo_entity_dict.py | 实体词条CRUD：insert_entities批量写入，delete_by_sample按样本删除 |
| repo_periodic_cache | src/persistence/repo_periodic_cache.py | 周期缓存CRUD：upsert_periodic(INSERT OR REPLACE)，get_periodic查询 |
| repo_task_history | src/persistence/repo_task_history.py | 任务历史写入：create_task创建记录，finish_task更新状态和统计 |
| main_window | src/ui/main_window.py | 主窗口：管理Tab切换（分类打标/样本入库）、双层进度条、滚动日志区（200行上限） |
| panel_classify | src/ui/panel_classify.py | 分类打标面板：文件选择(多xlsx)、导入预览弹窗(模态)、开始/取消按钮、任务小结、打开结果文件 |
| panel_sample_intake | src/ui/panel_sample_intake.py | 样本入库面板：导入历史标注文件，建立样本库 |
| tray_icon | src/ui/tray_icon.py | 系统托盘：pystray双态图标(Idle绿色/Running橙色)，全中文菜单，root.after线程安全回调分发 |
| first_run_guide | src/ui/first_run_guide.py | 首启引导：app_meta标记检查，tkinter模态弹窗，关闭后自动写入first_run_done |
| repo_decision_log | src/persistence/repo_decision_log.py | 决策日志CRUD：insert_decision写入，get_decisions_by_task按任务查询 |
| state_machine | src/pipeline/state_machine.py | 任务状态机：TaskState枚举(PENDING/RUNNING/DONE/FAILED/CANCELLED)，FileTask数据类，StateMachine管理批量文件状态流转，非法转换抛InvalidTransitionError |
| progress_bus | src/pipeline/progress_bus.py | 进度事件总线：EventType枚举(6种事件)，ProgressEvent frozen数据类，ProgressBus线程/进程安全队列通信，emit非阻塞put_nowait+poll批量取+clear清空 |
| task_orchestrator | src/pipeline/task_orchestrator.py | 任务编排器：submit_batch提交文件队列+后台线程驱动，子进程隔离执行(_worker_process)，cancel强中止(terminate+kill+.tmp清理≤2秒)，单文件失败隔离 |
| decision_pipeline | src/decision/decision_pipeline.py | 全流程Pipeline串联：run_classify_pipeline(Generator逐行yield+ClassifySummary)，run_intake_pipeline(入库+BM25索引rebuild)，冷启动/空行跳过/freetext缓存 |
| _pipeline_helpers | src/decision/_pipeline_helpers.py | Pipeline内部辅助：build_feature特征构建、retrieve_and_fuse三路检索+RRF、fetch_candidates候选组装、task_history创建/完成、decision_log写入 |
| scan_network_imports | scripts/scan_network_imports.py | AST网络库扫描：检测import/from/`__import__`/importlib.import_module对socket/requests/urllib/http.client/ftplib的引用，支持别名解析 |
| scan_hardcoded_terms | scripts/scan_hardcoded_terms.py | 硬编码业务词扫描：AST+正则检测源码字符串字面量中硬编码的分类标签，排除tests/config/settings |
| scan_bare_print | scripts/scan_bare_print.py | 裸print扫描：AST检测print/builtins.print调用，logging不误报 |
| security_check | scripts/security_check.py | 安全扫描入口聚合：run_all_checks串联三路扫描，任一失败返回exit code 1 |

## 关键数据结构

（待开发后定义）

## 高频改动点

（待开发后标注）

## 外部依赖

| 包名 | 版本 | 用途 |
|------|------|------|
| tomllib | stdlib (3.11+) | TOML 文件解析 |
| dataclasses | stdlib | 配置结构定义（frozen dataclass） |
| ahocorasick (pyahocorasick) | 第三方 | Aho-Corasick自动机，实体抽取用 |
| pystray | >=1.0 | 系统托盘图标，后台线程运行 |
| Pillow | >=9.0 | 动态生成16x16托盘图标(Idle/Running双态) |

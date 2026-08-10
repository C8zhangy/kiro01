### [2026-03-27 10:40:39] [版本: V6.2.1-DEBUG] Codex DEBUG 自主学习训练流终版手术蓝图

> **[状态说明]**: 已按本轮指令继续执行只读深挖；未修改任何 `src/` 源码、未引入新依赖。本轮新增结论是：后续若要打通 Excel 驱动训练流，必须把“链路接通”与“四层防护盾”一起落地，否则会把当前的假学习入口，升级成真污染入口。

### 1. 最终结论
- 上一轮关于“`self-learning` 面板未接训练执行器、仅做目录复制”的诊断仍然完全成立。
- 本轮继续下钻后确认：四大雷区里，**脏样本守门**、**字典冲突消解**、**时序特征冻结**、**学习率压制**，分别已经在现有代码里存在最适合的落刀层；不需要先引入第三方依赖，问题本质仍是内部装配缺失。
- 若要做成微创方案，最稳的路线不是把所有保护逻辑塞进一个大文件，而是保持：
  1. `self-learning` 新执行器负责“流式读取 + 样本分流 + 日志回报”
  2. 字典网关负责“去重后原子 upsert”
  3. 特征层负责“时序冻结但不破坏特征 schema”
  4. 训练层负责“低样本下 SAFE_TRAIN / SKIP_MODEL_UPDATE”
- 因此，推荐把上一次的**方案 A**升级为“**方案 A-Guarded**”：先打通链路，再把四层护盾按层落位。

### 2. 四大雷区与最佳拦截位
1. 雷区一：脏数据毒化
- **当前代码现实**:
  - `excel_validate_columns.py` 只能校验“列是否存在”，不能判断行级 Ground Truth 是否脏。
  - `confidence_interceptor_trigger.py` 已有 `DEFAULT_REVIEW_LABEL = "待人工复核"`，说明系统内部本来就存在“不可直接当真标签训练”的占位标签语义。
  - `feature_alignment_mapper.py::_deserialize_review_row()` 也已经把“`corrected_label` 为空”视为非法样本，但这套防线还只存在于“人工反馈 -> review_queue”路径，不存在于“Excel -> 自主学习”路径。
- **最干净的拦截位**:
  - 放在未来的 `src/dashboard_run_self_learning.py` 内部，位置应在 `read_excel_stream(..., enforce_feature_columns=True)` 之后、`FeatureEngineeringPipeline.transform_chunk()` 之前。
  - 原因：这时列名已被标准化为 `transaction_type` / `transaction_info` 等 canonical name，最适合做行级语义过滤；再晚一步就会让脏值进入特征构建、字典 staging 或模型 staging。
- **微创介入路线**:
  - 新增“样本守门 route strategy”，按行过滤：
    - `transaction_type` 为空、空白、`待人工复核`、`待复核`、`REVIEW`、`PENDING` 等占位标签时，拒绝进入训练。
    - `transaction_info` 为空或全空白时，拒绝进入字典写入。
    - 训练所需关键列如 `account_key` / `event_time` / `amount` 缺失时，可进入“仅字典、不训练”分流桶，而不是整批报废。
  - 守门结果应分成三桶：`trainable_rows`、`dictionary_rows`、`rejected_rows`，并将 reject 数量写回自主学习日志。
- **为什么不建议改在 `excel_validate_columns.py`**:
  - 该层只负责表头与映射，不应承担“标签语义是否合法”的业务判断；把脏样本语义硬塞进表头校验层，会让 header 逻辑和 training 逻辑耦合。

2. 雷区二：脏字典冲突
- **当前代码现实**:
  - `feedback_sync_rule_dictionary.py::_upsert_rule()` 现在已经不是裸 `INSERT`，而是 `ON CONFLICT(keyword) DO UPDATE`。
  - 换言之，当前系统并不存在“完全没有冲突保护”的问题；真正的风险是：同一批自主学习 Excel 内，**同一个 keyword 被多种 label 重复打标**，如果直接把“最后一条”写进 SQLite，会把冲突静默吞掉。
- **最干净的拦截位**:
  - 第一刀放在未来 `dashboard_run_self_learning.py` 的 chunk 聚合阶段，先把 `transaction_info -> transaction_type` 做批内归并。
  - 第二刀保留在 `feedback_sync_rule_dictionary.py`，由网关负责最终事务化 upsert。
- **微创介入路线**:
  - 在写库前按标准化后的 keyword 分组：
    - 一个 keyword 只对应一个 label：进入可写队列。
    - 一个 keyword 对应多个 label：进入冲突队列，直接 reject，不允许静默 last-write-wins。
  - 然后在 `FeedbackRuleDictionaryGateway` 中补一个 batch 入口，批量写入同一事务。
  - 若架构师坚持“SQL 写入启用 `INSERT OR REPLACE`”，我评估最稳的落点也应只限于这个 batch 入口，而不应全局替换现有 `_upsert_rule()`。
- **为何我更推荐保留现有 `ON CONFLICT DO UPDATE`**:
  - `INSERT OR REPLACE` 本质是 delete + insert，会重置 `created_at` 语义，并覆盖 `source_review_id` / `reviewer` 的连续性。
  - 当前规则表已经有 `created_at`、`updated_at`、`source_review_id`，更像审计对象，不适合全表切成 REPLACE 语义。
  - 结论：**“先批内去冲突，再走现有 UPSERT”比“直接 OR REPLACE”更稳。**

3. 雷区三：时序管窥断裂
- **当前代码现实**:
  - `feature_engineering_pipeline.py::transform_chunk()` 会无条件调用 `TemporalFeaturePipeline.build_features()`。
  - `temporal_feature_pipeline.py` 会无条件生成 `Diff_From_Recent_Large_In`、`Event_Freq_30d`、`Days_Since_Last_Same_Event` 三列。
  - 当样本太少、`Event_Time` 稀疏、`Account_Key` 覆盖差时，这三列会自然回落成 `0.0 / 0 / -1` 的伪中性值，但当前系统没有任何“低样本冻结开关”，也没有日志提醒“这是保护值不是事实值”。
  - 额外发现：时序状态按输入顺序推进，没有显式排序。如果未来导入的 Excel 本身乱序，低样本问题会进一步放大。
- **最干净的拦截位**:
  - 第一刀应由未来 `dashboard_run_self_learning.py` 在“脏样本过滤后”计算可用样本量、可用时间戳覆盖率。
  - 第二刀应落在 `feature_engineering_pipeline.py` 或 `temporal_feature_pipeline.py`，增加仅供自主学习调用的 `temporal_guard_mode`。
- **微创介入路线**:
  - 不建议删掉时序特征列，因为 `inference_predict_catboost.py` 的 `DEFAULT_FEATURE_COLUMNS` 已经固定包含这三列；删列会直接破坏训练/推理 schema 对齐。
  - 最稳做法是“局部冻结”：
    - `Diff_From_Recent_Large_In = 0.0`
    - `Event_Freq_30d = 0`
    - `Days_Since_Last_Same_Event = -1`
  - 冻结触发条件不应看原始 Excel 总行数，而应看**过滤脏样本后的可训练行数**、可用 `Event_Time` 行数、可用 `Account_Key` 行数。
  - 若未来不允许静默冻结，则至少要在 executor 日志中明确记录“低样本触发时序保护，本轮 temporal features frozen”。
- **为什么这层应该在特征层落刀**:
  - 只有特征层最清楚哪些列必须保留、哪些值是合法 neutral baseline。
  - 在 executor 外层手工改列值，容易把训练 schema 和推理 schema改散。

4. 雷区四：灾难性遗忘
- **当前代码现实**:
  - `adaptive_retraining_pipeline.py::DEFAULT_MODEL_PARAMS` 里的 `learning_rate` 固定为 `0.2`。
  - `TrainingChunkRouteStrategy.apply()` 现在只判断：
    - chunk 非空
    - `target_label.nunique() > 1`
  - 然后 `TrainingChunkRouteStrategy._train_chunk()` 就直接 `CatBoostClassifier(**model_params).fit(..., init_model=current_model)`。
  - 也就是说，当前训练层没有“低样本小步更新”的保护阀；只要标签数大于 1，就会带着固定学习率进入增量 fit。
- **最干净的拦截位**:
  - 必须放在 `adaptive_retraining_pipeline.py` 内部，而不是只放在新 executor。
  - 原因：未来除了自主学习面板，还可能有别的入口复用这个 retrain pipeline；把保护只写在面板层，后续其他调用方仍会绕过。
- **微创介入路线**:
  - 在 `TrainingChunkRouteStrategy` 旁增加训练参数守门 route：
    - `SKIP_MODEL_UPDATE`: 样本量过小，模型不更新，但允许仅做字典同步。
    - `SAFE_TRAIN`: 样本量勉强可训，压低 `learning_rate`，同时收缩 `iterations`。
    - `TRAIN`: 正常训练。
  - `SAFE_TRAIN` 应该直接在进入 `CatBoostClassifier(**model_params)` 前重写 params，而不是在 executor 里提前拼死写死常量。
  - 当前 `ModelArtifactRouteStrategy` 已经有 `backup -> replace` 机制，可作为后续失败回滚基础，但它不是预防遗忘的主盾，只是事后保险。
- **推荐态度**:
  - “压低 learning_rate”是必须的，但不够；还应同时增加**最小可训样本阈值**，否则只是慢一点遗忘，不是避免遗忘。

### 3. 终版实施蓝图（推荐：方案 A-Guarded）
1. 接通前台映射与后端 gating
- 修改 `src/dashboard_update_queue_item.py`
  - 去掉 `self-learning` 专属的“跳过强制列映射阻塞”分支。
  - 让 `self-learning` 至少与 `classification` 一样，强制确认 `transaction_type` / `transaction_info`。
- 修改 `src/frontend/src/dashboardPanelView.jsx`
  - 为 `self-learning` 面板补上“交易类型列 / 交易信息列”下拉框。
  - 文案从“无需输出列映射”改为“需确认监督标签列与字典实体列”。

2. 引入自主学习专用执行器，但只做编排，不吞底层逻辑
- 新增 `src/dashboard_run_self_learning.py`
  - 负责：
    - `read_excel_stream(..., batch_size=500, enforce_feature_columns=True)`
    - 调用样本守门 route
    - 将样本拆成 `trainable_rows` / `dictionary_rows` / `rejected_rows`
    - 记录日志和阶段统计
  - 不建议把时序冻结、字典写库、模型参数保护全部塞在同一文件里，避免突破 300 行红线。
- 修改 `src/dashboard_route_output.py`
  - `self-learning` 不再走 `persist(source_path, target_path)`，而是调用新的 `DashboardSelfLearningExecutor.execute()`。
- 修改 `src/dashboard_run_panel.py`
  - 将自主学习阶段日志从“执行学习归档 / 完成归档”改为更真实的阶段性日志：
    - `执行样本校验`
    - `构建训练特征`
    - `同步规则字典`
    - `安全增量重训`
    - `完成归档`

3. 把脏样本过滤留在执行器入口，把时序冻结留在特征层
- 修改 `src/feature_engineering_pipeline.py` 或 `src/temporal_feature_pipeline.py`
  - 增加仅供自主学习调用的 temporal guard route。
  - 默认行为不变，避免影响分类链。
- 守门顺序建议固定为：
  1. 表头标准化
  2. 行级 dirty label / dirty keyword 过滤
  3. 判断 temporal guard 是否触发
  4. 再进入特征工程

4. 把字典冲突保护留在规则网关，不污染 review_queue
- 修改 `src/feedback_sync_rule_dictionary.py`
  - 增加批量同步入口，支持：
    - 标准化 keyword
    - 批内冲突检测
    - 单事务 upsert
  - 优先保留现有 `ON CONFLICT DO UPDATE` 语义。
- **不建议** 把自主学习导入样本直接灌进 `review_queue`
  - `review_queue` 当前的语义是“低置信度 -> 人工纠偏 -> corrected sample”
  - 若把自主学习样本强塞进去，会污染审核账本与后续阈值逻辑

5. 把遗忘抑制留在训练器内部，而不是只写在面板层
- 修改 `src/adaptive_retraining_pipeline.py`
  - 增加训练参数守门 route，分流 `SKIP_MODEL_UPDATE / SAFE_TRAIN / TRAIN`
  - `SAFE_TRAIN` 里压制 `learning_rate`，并同步压缩 `iterations`
  - `SKIP_MODEL_UPDATE` 时仍允许本轮只做字典同步，避免“整轮白跑”
- 如需避免污染现有 `FeatureAlignmentMapper`
  - 建议新建 workbook/staging 专用 mapper，或让 `AdaptiveRetrainingPipeline` 接受可注入的 chunk source
  - 这样能复用训练器，不必把 Excel 解析逻辑硬塞进 `adaptive_retraining_pipeline.py`

6. 保护阈值应配置化，但必须放在业务规则配置层
- 若进入实施，建议将以下阈值放进 `business_rules.toml` 的新 section，而不是写进系统环境配置：
  - forbidden training labels
  - `min_temporal_rows`
  - `min_incremental_train_rows`
  - `safe_learning_rate_cap`
- 原因：这些都属于业务防护规则，不应越界写进 AI/system config，符合项目“配置物理隔离”红线。

### 4. 方案 A / B 最终对比
**方案 A-Guarded（推荐）**
- 核心思路：新增自主学习执行器，直接接 Excel 流，但四层护盾按层落位。
- 优点：
  - 与“自主学习面板”命名、架构师业务口径完全一致
  - dirty sample、dictionary、temporal、training param 的职责边界清晰
  - 不污染 `review_queue`
  - 后续 Flash 审计更容易对照模块责任
- 风险：
  - 需要新增 executor 与 workbook/staging 适配层
  - 改动文件数多于热修级补丁

**方案 B-Minimal Bridge（保底）**
- 核心思路：尽量复用现有反馈型底座，把 Excel 样本先桥接成 staging 记录，再借道现有训练器/字典网关。
- 优点：
  - 对 `AdaptiveRetrainingPipeline` 本体侵入较小
  - 上线速度可能更快
- 风险：
  - 极易把守门逻辑散落在 executor、staging、mapper 三层
  - 如果偷懒直接复用 `review_queue`，会立刻污染“待复核/人工纠偏”账本
  - 后续审计时更难分清“人工样本”和“自主学习样本”

### 5. 我对架构师本轮四个指定动作的评估结论
- **拦截“待复核/空值”等脏字**：应该做，而且必须放在 `read_excel_stream` 之后、`FeatureEngineeringPipeline` 之前。
- **SQL 写入启用 `INSERT OR REPLACE`**：我不建议在规则字典主表上直接全量改成 `OR REPLACE`；更稳的是“批内去冲突 + 现有 UPSERT”。若一定要 `REPLACE`，也应只局限在新的 batch flush 路径。
- **校验 `len(df)` 是否足以支撑时序特征，或局部冻结**：应该做，而且优先选择“局部冻结、保留列 schema”，不要删列。
- **模型更新阶段压制 `learning_rate`**：必须做，但要和“最小可训样本阈值”同时落地，单独降学习率不够。

### 6. 建议最终介入文件清单
- `src/dashboard_update_queue_item.py`
- `src/frontend/src/dashboardPanelView.jsx`
- `src/dashboard_route_output.py`
- `src/dashboard_run_panel.py`
- 新增 `src/dashboard_run_self_learning.py`
- 修改 `src/feature_engineering_pipeline.py` 或 `src/temporal_feature_pipeline.py`
- 修改 `src/feedback_sync_rule_dictionary.py`
- 修改 `src/adaptive_retraining_pipeline.py`
- 视拍板结果，新增 workbook/staging mapper（不建议复用 `review_queue`）
- 视拍板结果，给 `business_rules.toml` 增加 guard section

### 7. 依赖与阻塞结论
- 当前看不到缺失第三方依赖的证据。
- 真正阻塞点仍然是：**缺执行器、缺样本守门、缺时序冻结、缺训练参数保护**。
- 结论上，项目已经具备足够多的现成底座可以承接改造；等待架构师拍板后即可进入有写权限的手术阶段。

> **结论**：推荐按“方案 A-Guarded”开刀。若仅打通链路、不加四层护盾，后果不是“学习无效”，而是“模型与字典被脏样本稳定污染”。本轮终版蓝图已具备实施粒度，等待架构师中控审批。

### [2026-03-27 10:22:46] [版本: V6.2.0-DEBUG] Codex DEBUG 自主学习级联提取链路诊断书

> **[状态说明]**: 已按架构师要求执行只读溯源；未修改任何 `src/` 源码、未引入新依赖。本次结论指向“架构断链”，不是第三方依赖缺失。

### 1. 结论总览
- 当前 `self-learning` 面板并没有接入真正的“学习重训”执行器；运行时只做文件归档/复制，不会读取 `*交易类型` / `*交易信息` 两列，更不会驱动 CatBoost 增量训练或 FlashText 字典更新。
- 现有增量训练链路不是 Excel 驱动，而是 `review_queue.feature_payload` 驱动；数据来源是人工复核回流，而不是“自主学习面板”导入的工作簿。
- 因此，源码里搜索不到针对 `*交易类型` 与 `*交易信息` 的“自主学习列读取逻辑”不是偶然漏写，而是整条链路没有被接上。

### 2. 根因拆解
1. 自主学习面板在队列层主动跳过两列阻断
- `business_rules.toml` 把 `transaction_type` 与 `transaction_info` 都声明为 `required = true` 且 `blocking = true`。
- 但 `src/dashboard_update_queue_item.py::_apply_validation_snapshot()` 在 `panel_id == "self-learning"` 分支里强制 `column_mapping_required = False`，并调用 `build_self_learning_message()` 输出“已跳过强制列映射阻塞”。
- 这意味着后端队列层已经放弃要求自主学习面板确认 `*交易类型` / `*交易信息`。

2. 前端只给分类面板暴露两列映射入口
- `src/frontend/src/dashboardPanelView.jsx::buildQueueColumns()` 只有 `classification` 面板会渲染“交易类型列 / 交易信息列”两个下拉框；`self-learning` 仅能确认标题行。
- 同文件指导文案还明确写着“自主学习面板...无需输出列映射”，与架构师当前要求相冲突。

3. 自主学习运行链没有训练执行器，只有归档复制
- `src/dashboard_run_panel.py::_run_queue_item()` 对非 `classification` 面板的步骤文案是“执行学习归档 / 完成归档”。
- `src/dashboard_route_output.py::_write_queue_item_output()` 只在 `panel_id == "classification"` 时调用 `DashboardClassificationExecutor.execute()`；其他面板统一走 `RoutedArtifactPersistStrategy.persist()`，即直接复制源文件。
- `src/dashboard_run_strategies.py::PanelArtifactKindStrategy` 还把 `self-learning` 伪装成 `model_weight` 产物路由，造成“像在训练、实际上只是把 Excel 归档到 01模型训练”的错觉。

4. 真实的增量训练链是“人工反馈数据库 -> 特征对齐 -> CatBoost”
- `src/human_feedback_repository.py::apply_feedback()` 会在人工修正后提交事务。
- `src/feature_alignment_mapper.py::stream_corrected_chunks()` 直接从 `review_queue` 读取 `feature_payload` + `corrected_label`，并不读 Excel。
- `src/adaptive_retraining_pipeline.py::AdaptiveRetrainingPipeline.retrain()` 只消费上述对齐后的 DataFrame chunk。
- 这解释了为什么当前检索不到“从自主学习工作簿中选取 `*交易类型` / `*交易信息` 作为训练输入”的代码：现有训练器的输入源根本不是工作簿。

5. FlashText/规则字典也挂在人工反馈回流，而不是自主学习面板
- `src/feedback_sync_rule_dictionary.py::sync_feedback_rule()` 只从 `feature_payload` 里抽 `Combined_Text / transaction_info / Memo`。
- 触发点在 `src/feedback_route_review_queue.py::apply_feedback_transaction()`，仍然是“人工纠偏”事务的一部分。
- 也就是说，`*交易信息` 对字典更新的重要性被实现到了“人工反馈回写”路径上，但没有实现到“自主学习导入 Excel”路径上。

6. 现有“反馈触发重训”装配件在生产代码里未挂载到面板
- `src/adaptive_retraining_pipeline.py::build_adaptive_retraining_feedback_trigger()` 和 `src/adaptive_trigger_retraining.py` 都存在，但全局检索没有找到生产代码对该 builder 的调用。
- 当前唯一明确实例化 `HumanFeedbackRepository` + `ConfidenceInterceptorTrigger` 的位置是 `src/stress_test_extreme_v4.py` 压测脚本；且这里也没有注册 `feedback_hooks` 去触发 `AdaptiveRetrainingFeedbackTrigger`。
- 说明“低置信度入复核队列”和“反馈后自动重训”本身仍偏底层组件，尚未真正挂入当前面板生命周期。

### 3. 受灾面评估
- 自主学习面板导入的 Excel 目前不会参与 CatBoost 增量训练。
- 同一批 Excel 里的 `*交易信息` 也不会进入 FlashText/规则字典热更新。
- 用户把文件拖入“自主学习”后，只会得到目录归档效果，无法形成预期的“双任务模型级联更新”。
- 因为 `transaction_type` / `transaction_info` 在字段注册表中仍被标记为 `blocking`，当前“前台承诺”与“后台执行”已经发生语义分裂，后续若直接修补局部 if-else 容易继续制造假入口。

### 4. 最佳手术位与修改方案
**方案 A：按架构师语义把 `self-learning` 面板改成真正的 Excel 驱动训练入口。**
- 切入点 1：`src/dashboard_update_queue_item.py::_apply_validation_snapshot()`。
  让 `self-learning` 与 `classification` 一样，至少强制确认 `transaction_type` / `transaction_info` 两列，不再跳过阻断。
- 切入点 2：`src/frontend/src/dashboardPanelView.jsx::buildQueueColumns()`。
  为 `self-learning` 面板补上两列映射控件，前后端语义对齐。
- 切入点 3：新增独立执行器，建议文件名 `src/dashboard_run_self_learning.py`。
  在 `DashboardSelfLearningExecutor.execute()` 内复用 `read_excel_stream(..., batch_size=500, column_mapping=..., enforce_feature_columns=True)` + `FeatureEngineeringPipeline.transform_chunk()`；先读取 `transaction_type` 作为监督标签，再读取 `transaction_info` 作为规则字典录入源。
- 切入点 4：`src/dashboard_route_output.py::_write_queue_item_output()`。
  把 `self-learning` 从“直接 copy”改为调用新的学习执行器。
- 切入点 5：模型与字典更新层。
  建议新增 workbook/staging 适配层，把 Excel chunk 转成训练样本与规则样本，再调用 `AdaptiveRetrainingPipeline` 和字典 upsert gateway；避免污染现有 `review_queue` 语义。
- 优点：最符合当前产品命名与架构师口径；链路清晰，未来容易维护；不会继续把“归档”伪装成“学习”。
- 风险：改动面最大，需要补齐训练样本 staging、模型落盘策略、重复样本去重和日志埋点。

**方案 B：最小侵入复用现有反馈型底座，为自主学习面板增加“导入适配器”。**
- 保持 `AdaptiveRetrainingPipeline` 仍以表结构样本为输入，不直接改训练器。
- 在 `self-learning` 面板新增一个“Excel -> 训练 staging / 规则 staging”适配层，把 `transaction_type` / `transaction_info` 以及特征字段整理成与现有 `feature_payload` 兼容的记录，再批量调用现有训练/字典模块。
- 仍需补齐 `self-learning` 的两列映射 UI 与后端 gating。
- 优点：对 `AdaptiveRetrainingPipeline` 本体侵入较小，能最大化复用现有 `FeatureAlignmentMapper` / `FeedbackRuleDictionaryGateway` 周边设施。
- 风险：如果直接复用 `review_queue` 会污染“人工复核纠偏账本”；如果新建 staging 表，则还需额外加一层 source strategy，语义比方案 A 更绕。

### 5. 推荐拍板
- **推荐优先选择方案 A。**
- 原因：当前不是“小漏字段”，而是“面板入口、数据来源、训练执行器”三层都没接上。继续在现有反馈链路上打补丁，短期可跑，长期会把“人工纠偏样本”和“自主学习导入样本”混成一锅，后续审计、追溯和阈值控制都会更难。

### 6. 无需新增第三方依赖的结论
- 目前看不到第三方包缺失问题。
- 阻塞点是内部装配缺失：缺少 `self-learning -> Excel 流式读取 -> 特征构建 -> 模型/字典更新` 的业务 wiring。
- 因此本轮不建议先引入新依赖，先由架构师拍板链路形态。

### 7. 若获批进入实施，建议介入文件清单
- `src/dashboard_update_queue_item.py`
- `src/dashboard_route_output.py`
- `src/dashboard_run_panel.py`
- `src/frontend/src/dashboardPanelView.jsx`
- 新增 `src/dashboard_run_self_learning.py`
- 视拍板结果，扩展 `src/adaptive_retraining_pipeline.py` 或新增 workbook/staging 适配模块
- 视拍板结果，扩展 `src/feedback_sync_rule_dictionary.py` 或新增批量规则同步模块

> **结论**：当前缺失并非单一字段漏读，而是“自主学习面板尚未真正接入训练链路”。等待架构师选定方案后，我再进入有写权限的定向手术阶段。

### [2026-03-26 19:29:53] [版本: V6.1.3-DEBUG] Codex DEBUG 缺陷诊断书 (全盘隔离版)

> **[状态说明]**: 已遵照架构师指令执行只读代码勘探，当前业务代码处于锁定状态，无任何越权修改。

### 1. 自动映射逃逸与打标落空
* **根因定位**: `src/excel_validate_columns.py` 的 `evaluate_column_mapping()` 会对整套列规则逐项计算 `missing_blocking_fields`，而 `src/dashboard_update_queue_item.py` 的 `_apply_validation_snapshot()` 在 Line 189 直接用 `bool(validation.missing_blocking_fields)` 决定 `column_mapping_required`。这意味着只要整套 catalog 里还残留任意一个 blocking 字段未解出，分类面板就会继续停留在“需要人工映射”，即便 `transaction_type_column` 和 `transaction_info_column` 已经分别在 Line 160-161 被自动解出。前端 `dashboardPanelView.jsx` 实际只暴露“交易类型列 / 交易信息列”两个下拉框，因此用户看到的是“两个关键列已命中，但系统仍不放行”的错位门禁。与此同时，`src/dashboard_run_classification.py` 的执行链只在 `_resolve_target_column()` 中解析 `transaction_type_column`，`CellWriteBinding` 也只绑定 `classification_label -> target_column`，`_iter_write_back_rows()` 查询结果更只取 `classification_label`；`transaction_info_column` 从头到尾没有进入回写绑定链路，提取分支算出来的 extraction 结果也没有被带进最终写回，因此会出现“交易信息列落空 / 定位丢失”的第二层盲区。
* **【方案 A 修复策略】**: 将“分类面板可放行条件”和“全量特征列校验条件”彻底拆开。对分类面板单独引入 panel-scoped validation strategy，只把 `transaction_type` 与 `transaction_info` 视为前台阻断字段；其他训练/特征类 blocking 字段继续保留给后端训练链使用，不再拿来阻断分类面板。执行链同步升级为“双目标列回写”：将 `_resolve_target_column()` 扩展为 `_resolve_target_columns()`，同时解析 `transaction_type_column` 与 `transaction_info_column`，并让 `_iter_write_back_rows()` 输出分类结果与提取结果两套 payload，再由 `CellWriteBinding` 一次性绑定到两个真实列位。这个方案改动面较大，但能把“门禁判定”和“回写落点”统一成同一份面板语义。
* **【方案 B 修复策略】**: 维持现有 catalog 结构不动，只在分类队列层做最小收口。具体做法是：在 `_apply_validation_snapshot()` 中不再直接使用 `missing_blocking_fields` 全量判定，而是只抽取 `field_key in {"transaction_type", "transaction_info"}` 的未命中项来决定 `column_mapping_required`；同时在 `dashboard_run_classification.py` 内补一个最小双列回写分支，把 `transaction_info_column` 纳入解析和写回。该方案侵入性更小，适合作为热修方向，但风险是“分类面板专属例外逻辑”会继续散落在 UI/执行层，而不是沉回统一策略层。

### 2. 日志不可复制锁定
* **根因定位**: `src/frontend/src/styles.css` 的 `.log-viewport` 已经具备 `cursor: text`、`user-select: text` 和 `-webkit-user-select: text`，所以 CSS 层本身并不是主阻断点。真正的问题在 `src/frontend/src/dashboardPanelView.jsx`：日志区是否继续自动滚动，完全由 `shouldStickToBottomRef` 和 `hasViewportSelection(viewport)` 共同控制；但 `shouldStickToBottomRef` 只在 `scroll` 事件里更新，而用户用鼠标按下并拖拽文本时并不会先触发滚动事件，导致它仍然维持 `true`。一旦日志在用户形成稳定选区之前继续追加，`useEffect([panelState.logs.length])` 会立刻执行 `viewport.scrollTop = viewport.scrollHeight`。此时 `window.getSelection()` 要么还处于 collapsed，要么 anchor/focus 尚未稳定落在 viewport 内，于是自动滚动先一步把视口拉走，用户选区被持续打断，表现出来就是“明明允许 text selection，但怎么都复制不住”。
* **【方案 A 修复策略】**: 在前端引入明确的“日志交互暂停态”。例如为 `.log-viewport` 增加 `mousedown` / `mouseup` / `pointerdown` / `pointerup` / `selectionchange` 组合监听，只要用户进入拖拽选区、长按复制或 hover 阅读阶段，就把自动滚动显式熔断；待选区释放后再恢复粘底。这个方案最稳，能从交互状态层面彻底切开“监控持续滚动”和“用户手动复制”两个行为。
* **【方案 B 修复策略】**: 不再默认对每次日志追加都强制粘底，而是把自动滚动降级为显式模式。例如仅当用户主动点击“回到底部”或视口已经处于底部且最近一次输入不是鼠标选区时才滚动；否则新日志只追加、不抢视口。这个方案实现更轻，但会改变当前日志面板的默认体验，需要架构师确认是否接受“默认不强制追尾”的交互取舍。

### 3. 三色输出目录污染
* **根因定位**: `src/file_routing_engine.py` 的 `ArtifactDirectoryRouteStrategy._allowed_kinds` 只限制“最终产物”能落到哪些业务目录，但 `SourceSnapshotRouteStrategy.copy()` 在 Line 160-167 对所有 route 一律执行 `shutil.copy2(..., raw_batch_dir / source_name)`，没有区分 `classification` 还是 `training`。`OutputRouter.prepare_batch()` 也会在每次建批时无条件创建 `raw_batch_dir`，随后马上调用这条 source snapshot 复制链。因此，自主学习面板虽然在 `dashboard_run_strategies.py` 中被正确映射成 `route_name = "training"`、`artifact_kind = "model_weight"`，最终模型文件会进 `01模型训练`，但它的原始输入文件仍然会被同样复制进 `02原始文件`。再往上看，`src/dashboard_run_panel.py` 在一次面板执行期间会复用同一个 `routed_batch`，后续队列文件会持续调用 `_persist_source_snapshot()` 向同一批次的 `raw_batch_dir` 追加快照，这就把“训练面板源文件也混入原始文件区”的体感进一步放大了。
* **【方案 A 修复策略】**: 让 source snapshot 复制也进入路由策略体系，不再对所有 route 一刀切。最直接的做法是把 `SourceSnapshotRouteStrategy.copy()` 改成接收完整 `RoutedBatch`，当 `batch.route_name == "training"` 时禁止向 `raw_batch_dir` 复制源文件，或者改为写入训练专属快照目录。这样可以彻底阻断自主学习文件流入 `02原始文件`。
* **【方案 B 修复策略】**: 保留“所有任务都做源文件留痕”的思路，但把快照目录从共享 `raw_root` 拆成按业务分流的子根目录，例如为 training 单独增加 `training_raw_root`，或在 `raw_root` 下继续分 `classification/` 与 `training/` 两级。这样既保住审计追溯能力，也能避免用户从目录视角看到两类文件混放。不过这会扩大目录结构与历史批次兼容面的变更范围。

> **等待架构师检阅，以便择定路线后下发带有写权限的 `CURRENT_TASK.md`**。

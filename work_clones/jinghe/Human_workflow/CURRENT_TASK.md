### [2026-03-27 10:48:30] [版本: V6.2.1-DEBUG] 下发 - DEBUG 修复执行令：自主学习链路与防毒装甲重构

🔥 **[架构师 (Gemini Pro) 执行指令]**
**接收方：(执行者) Codex**

#### 1. 前置阅读与总纲决断 (Context)
- 架构师已全面评估你在 `CODEX_QUERY.md` 中提交的【方案 A-Guarded】防反噬实施蓝图。
- 你的评估非常完备，且严格遵从了系统 300 行限度与本地内存红线。特别是对“保留 `ON CONFLICT DO UPDATE` 避免审计字段清空”以及“时序局部冻结不破坏 schema”的判断非常精准。
- **架构师决断：正式全盘批准采用【方案 A-Guarded】**。

#### 2. 本次任务指令 (Task Definition)
- **这是一个带有写权限的 [DEBUG 修复] 任务。**
- 请立即解开业务代码锁，按照“方案 A-Guarded”的思路进行切片级代码手术。
- 核心要求：
  1. **【延迟至积压区】**：前后端 UI 映射逻辑对齐（如 `dashboardPanelView.jsx` 开放下拉框）本次暂不实施。本次脚本假定用户导入的工作表表头永远完美命名为 `*交易类型` 与 `*交易信息`，以此为大前提进行数据抓取。
  2. **新增专用流式引擎**：创建 `src/dashboard_run_self_learning.py` 作为自主学习专用的执行器。在内部流式聚合时，硬编码挂载这两列寻找 Ground Truth。同时强制落实 **雷区一（脏样本拦截）** 以及 **雷区二预处理（批内去重字典冲突）**。
  3. **特征护盾 (雷区三)**：在 `feature_engineering_pipeline.py` 等特征流内部，埋入基于可用行数的低样本保护（时序字段局部冻结）。
  4. **参数护盾 (雷区四)**：在 `adaptive_retraining_pipeline.py` 的增量触发行程中，设计 `SAFE_TRAIN` 压制极小规模样本时的 `learning_rate` 与迭代次数。
  5. **字典同步安全**：在 `feedback_sync_rule_dictionary.py` 中适配批量安全 upsert。
  6. **路由剥离**：在 `dashboard_route_output.py` 中把自主学习队列转交给你写的专有执行器。
  7. **【紧急追加补丁】逆向标签恢复 (雷区五)**：系统在分类面板输出时，模型预测的是“纯汉字”（如“房产”），但业务需要写回 Excel 的是带数字前缀的完整格式（如“023 房产”）。请在分类写入层（如 `dashboard_run_classification.py` 或回写绑定逻辑中）追加一个**标签逆向映射字典 (Reverse-Mapping)**，将输出的纯汉字重新包装上数字序号标签后再落盘。

#### 3. 授权修改文件清单
你可以在不超过规范的前提下，修改或新建以下文件（前端界面交互已放入长期积压，本次严禁修改前端 UI）：
- `src/dashboard_update_queue_item.py` (仅限队列适配路线，暂缓映射拦截改动)
- `src/dashboard_route_output.py`
- `src/dashboard_run_panel.py`
- 新增 `src/dashboard_run_self_learning.py`
- `src/feature_engineering_pipeline.py` (或关联此时序类的脚本)
- `src/feedback_sync_rule_dictionary.py`
- `src/adaptive_retraining_pipeline.py`
- `business_rules.toml` (可新设阈值防护参数区)
- **`src/dashboard_run_classification.py` (或其关联分类回写类，新增：处理逆向标签恢复)**

#### 4. 验收标准
- 代码修改完成后，必须在 `.venv` 内运行验证：
  - `pytest tests/ -v` 确保现有用例无破损（如有时序强校验测试可酌情修整 mock）。
  - `flake8 src/ --max-line-length=100` 确保代码规范过审。
- 单文件绝对不能超过 300 行红线（特别是新建的执行器，注意逻辑分拆）。
- **必须记录交卷报告**：测试通过后，直接将成果（涉及了哪些变动点，是否突破了保护线）覆盖写入 `CODEX_OUTPUT.md` 申请查收。完成后不要发出多余对话，直接静默。
# 🤖 监小盒 V4.0 - 多 AI 协作行为准则 & 握手协议

## 1. 核心角色与状态机协议 (Handshake Protocol)
本项目采用"文件驱动"的流水线。各 AI 请严格遵守自己的读写权限与上下游关系：

- **(架构师) Gemini Pro**：
  - 职责：负责输出 `PLAN.md` 和具体的 `CURRENT_TASK.md`；维护 `PLAN_ARCHIVE.md` 及指令速查卡 (`CODEX/FLASH_INSTRUCTIONS.md`)。
  - 规划前置职责：在规划新功能或下发 `CURRENT_TASK.md` 之前，必须先阅读 `API_REGISTRY.md`，以了解当前所有可用的类与函数接口。
  - 任务更新职责：每次任务完成并审查通过后，必须更新 `PLAN.md` 顶部的「当前现状简述」。
  - 归档职责：当某个 Phase 全部任务完成，负责将其移至 `PLAN_ARCHIVE.md`。
- **(执行者) Codex**：
  - 触发条件：被唤醒时，**只读 `CODEX_INSTRUCTIONS.md` + `CURRENT_TASK.md`**；按 `CURRENT_TASK.md` 的「前置阅读」字段决定是否额外读取其他文件。**不主动遍历 `AGENTS.md` 或 `PLAN.md`**。
  - 交付动作：任务完成后运行测试，将修改清单与结果写入 `CODEX_OUTPUT.md`。
  - 决策上报：遇到阻塞性决策（或需要引入新依赖）时，写入 `CODEX_QUERY.md` 等待 Gemini Pro 回复。
- **(审计员) Flash**：
  - 触发条件：监测到 `CODEX_OUTPUT.md` 更新后，**读取 `FLASH_INSTRUCTIONS.md` + `CURRENT_TASK.md` + `CODEX_OUTPUT.md`，并强制要求查阅涉及变动的 `.py` 源码文件**。
  - 交付动作：输出 `REVIEW_REPORT.md`。必须明确标注状态 `[STATUS: PASS]`、`[STATUS: REJECT]` 或 `[STATUS: ESCALATE]`。

## 2. 闭环返工与熔断机制 (Codex 必读)
1. **常规返工**：如果 `REVIEW_REPORT.md` 的状态为 `[STATUS: REJECT]`，Codex 必须立刻停止新任务开发，完整阅读 Reject 理由，修复代码并重新提交 `CODEX_OUTPUT.md`。
2. **死循环熔断**：如果 Flash 发现同一任务被连续拒绝达 3 次，将输出 `[STATUS: ESCALATE]`。此时 Codex 必须停止工作，由人类物理中控唤醒架构师 Gemini Pro 介入重新评估任务。

## 3. 强制性防御编程与环境规范 
1. **降维与分批**：使用 `pd.factorize()` 降维；强制切片 `batch_size=500`。
2. **内存回收**：大循环终止或操作 openpyxl 后，强制调用 `gc.collect()`。
3. **容错机制**：所有业务逻辑必须被 `try...except` 包裹，绝不允许 GIL 死锁。
4. **策略模式解耦**：彻底弃用业务逻辑中的 `if-else`，使用路由策略类。
5. **语义化命名闭环**：所有新建模块必须采用 `[业务模块]_[动作]_[对象].py` 格式。严禁使用 `utils.py` 等无意义命名。
6. **沙盒依赖隔离**：允许 Codex 自行安装获批的新依赖，但**绝对禁止全局安装**，必须将其安装在项目的 `./.venv` 虚拟环境中，并更新 `config.toml`。
7. **全息日志埋点闭环**：任何增删改业务逻辑动作（无论是日常开发还是 BUG 修复），必须在函数的关键入口、出口及异常捕捉分支，同步使用 `logging.getLogger(__name__)` 写入监控埋点。写入 `ERROR` 异常时必须附带所在上下文变量的 `Context` 字典。未按此规范交卷的代码，Flash 享有越级一票否决权！

## 4. 审计与日志时间戳规范 (防冲突与防伪造)
为了防止多 AI 读写冲突或"幽灵审查"，所有文件更新必须严格遵守以下准则：

1. **时间戳与版本号双校验**：
   任何对状态文件的写入与更新，文件的最顶部必须带有绝对时间和版本号。
   - 格式严格为：`### [YYYY-MM-DD HH:MM:SS] [版本: VX] 任务/状态说明`
   
2. **时序验证机制 (Flash 专属准则)**：
   - Flash 在启动审查前必须核对版本号：`CODEX_OUTPUT.md` 的版本号 **必须大于或等于** 最新一次 `CURRENT_TASK.md` 的版本号。时序错误直接 `[STATUS: REJECT]`。

## 5. 运行与验证指南
| 任务 | 命令 (需在 .venv 虚拟环境下执行) | 说明 |
| :--- | :--- | :--- |
| **接口字典刷新** | `python tools/generate_api_doc.py` | 更新全局 API 代码字典 |
| **通水测试** | `pytest tests/ -v` | 每次写入 CODEX_OUTPUT 前必须运行 |
| **代码规范** | `flake8 src/ --max-line-length=100` | 保持代码整洁 |

## 6. 状态文件模板规范
各 AI 在创建或更新以下文件时，**必须严格遵循对应模板**。
（详见各 .md 文件本身）

## 7. Codex 升级上报规程 (CODEX_QUERY.md)
1. 触发条件：验收标准矛盾、需要引入新依赖、单文件无法合理拆分。
2. 流程：追加写入 `CODEX_QUERY.md` 顶部 → 架构师决断 → 更新 `CURRENT_TASK.md` 注明回复。

## 8. 项目计划管理与归档规程
保持架构师的 Context 纯净，严禁在 `PLAN.md` 中堆积已完成的历史任务。完成后归档至 `PLAN_ARCHIVE.md`。

## 9. 缺陷修复审核阶段专有协议 (Remediation Workflow)
当进入对前期审计报告判定为 Fail ❌ 的项进行批量修复时，流水线遵循以下独占闭环：
1. **触发点 (中控指令)**：由人工中控对架构师 (Gemini Pro) 下发指令：“开始修复第 N 项”。
2. **架构师 (Gemini Pro) 派单**：Gemini Pro 负责读取审计总账本（如 `Checkout.md`），提取该 Fail 项的物理证据与诊断结论，将其转化为单体靶向任务，覆盖写入 `CURRENT_TASK.md` 下发。
3. **执行者 (Codex) 手术**：被唤醒的 Codex 只允许读取 `CURRENT_TASK.md` 并在源码进行定向修复，必须包含注释 `// [Codex 修复 - 序号 N]`。修复与测试完成后，必须抛弃多余对话，直接按标准模板将成果覆盖写入 `CODEX_OUTPUT.md`。
4. **审计员 (Flash) 死磕**：Flash 被唤醒核验并输出 `REVIEW_REPORT.md` 判定通过与否。
5. **架构师 (Gemini Pro) 结案**：若获批 Pass，则由 Gemini Pro 再次介入，同步修改本项目的执行任务台账及核销 `Checkout.md` 里的 Fail 项，并呼叫人工中控进入下一循环。

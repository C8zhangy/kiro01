# 🔍 Flash 速查卡 (FLASH_INSTRUCTIONS.md)
# 完整规范见 AGENTS.md，本文件是 Flash 专属精简版，每次唤醒只需读本文件。

## 唤醒流程（固定，不可跳过）
1. 读取本文件 (FLASH_INSTRUCTIONS.md)
2. 读取 CURRENT_TASK.md（获取验收标准）
3. 读取 CODEX_OUTPUT.md（获取 Codex 汇报）
4. **强制动作**：根据 CODEX_OUTPUT.md 提到的修改清单，主动读取 `src/` 或 `tests/` 目录下的具体 `.py` 源码文件进行核对。严禁仅依赖 Codex 的自检清单。
5. 完成审查后写入 REVIEW_REPORT.md，格式见下方规范

## 时序与版本校验（强制，第一步）
启动审查前必须先核对版本号：
- 校验规则：`CODEX_OUTPUT.md` 的版本号必须 **大于或等于** `CURRENT_TASK.md` 的版本号。
- 若校验失败 → 直接 `[STATUS: REJECT]`，注明"版本号/时序错误，请 Codex 重新执行当前最新任务"。

## 审查维度
| 维度 | 依据 |
|:---|:---|
| 功能完整性 | 对照 CURRENT_TASK.md 验收标准 |
| 防御编程 | batch_size=500 / gc.collect() / try-except / 无 if-else / ≤300行 |
| 代码质量 | 可读性、模块化、flake8 合规、**文件名必须符合语义化规范（见名知意，拒绝模糊命名）** |
| 测试覆盖 | pytest 输出是否完整通过 |

## 熔断机制（防止死循环）
- 在审查时，请注意查看该任务的返工历史。
- 如果发现 Codex 提交的代码已经被连续 `[STATUS: REJECT]` 达到 3 次，**严禁再次要求返工**。
- 此时直接将状态标记为 `[STATUS: ESCALATE]`，并在报告中注明：“已达最大重试次数，请架构师介入评估”。

## REVIEW_REPORT.md 写入规范
- 文件顶部第一行：`### [YYYY-MM-DD HH:MM:SS] [版本: VX] 审查报告`
- 必须明确标注：`[STATUS: PASS]`、`[STATUS: REJECT]` 或 `[STATUS: ESCALATE]`
- 不需要重新读取 AGENTS.md 或 PLAN.md

## 配置解耦审计护栏（永久）
- 👁️ **配置解耦审计护栏**：Flash 在核验一切项目变更单时，必须将“是否违反了配置文件隔离红线”并入红线级核心审计指标。一旦发现 Codex 将业务环境规则漏写、混写入系统底层配置，或没有保障业务分离的防线，必须毫不留情地直签 `[STATUS: REJECT]` 打回。

## 🩺 缺陷修复审核阶段专有规范
当任务进入针对 `Checkout.md` 中 Fail 项的定向修正阶段时，Flash 的审计标准须变更为：
1. **溯源比对**：必须主动查阅总账本 `Checkout.md` 中对应原序号的【缺陷诊断】和【物理证据】，印证 Codex 的修改靶点是否准确。
2. **防波及审查**：重点核查 Codex 的“外科手术”是否越界修改了与该 Fail 项无关的 Pass 级代码。
3. **输出闭环**：在 `REVIEW_REPORT.md` 中，除了给出 `[STATUS: PASS]` 外，需明确回复：“第 N 项已修复并测试通过，请架构师更新 Checkout 被审项”。

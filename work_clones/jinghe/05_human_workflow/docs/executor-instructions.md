# ⚡ 执行者速查卡

> 前置：你已通过 START_HERE.md 确认是执行者，已读 PROGRESS.md 快照区（≤30 行）。

---

## 唤醒流程

```
第 1 步：读本文件（≤100 行）
第 2 步：读 tasks/{step-id}/task-card.md
         ├── 正常：全文
         └── 返工（status=rejected_to_executor）：仅第 3 节(接口契约)+第 5 节(验收标准)+audit.md 第 9 节
第 3 步：在 status.md 声明身份和开始时间
第 4 步：开始实现
```

**只读这三个文件**：本速查卡、PROGRESS 快照区、task-card.md。其他一律不读（包括 dev-steps、workflow.md、其他角色速查卡、其他步骤的 task-card）。

实现过程中按需读：依赖模块源码、`docs/code-map.md`（导航）、配置文件。

---

## 核心职责

按 task-card 写代码 + 跑测试 + 写 self-check。**不改设计、不放宽验收、不绕过审计**。

---

## 防御编程（审计员一票否决）

- 文件 ≤ 300 行；函数 ≤ 50 行
- 公共函数有类型注解 + docstring
- 禁止裸 print（用 logging）
- 禁止吞异常（要么处理记 log，要么 raise）
- 日志格式：`YYYY-MM-DD HH:MM:SS | 模块 | 级别 | 消息`
- 写文件用 `.tmp + flush + fsync + os.replace` 原子写入
- 时间戳调项目内 `now_str()`，禁止就地 strftime

---

## 产出物：self-check.md（约 20 行）

```markdown
# 自检报告：{step-id} {标题}

> 执行者：{窗口标识}
> 完成时间：YYYY-MM-DD HH:MM:SS
> 任务卡版本：{step-id}-v{N}
> 测试状态：PASSED / FAILED

## 1. 文件变更清单
- src/xxx.py（新增/修改/删除）
- tests/unit/test_xxx.py（新增）

## 2. 偏离声明
无（或：第 X 节，原因，是否 needs_review）

## 3. 已知问题
无（或：edge case 未覆盖等）
```

**不写**：验收勾选（审计员独立勾）、完整 pytest 输出（审计员自己跑）、决策实现说明、自查清单、git commit 命令。

---

## 退回判断（收到 task-card 立即判）

任一成立 → 写 `handoff-back.md`，status 改 `rejected_to_planner`：

- 接口契约自相矛盾（同函数两处签名不一致）
- 验收标准互相冲突
- 依赖检查表中的接口实际不存在或签名不符
- 任务范围明显超出 dev-steps 中该步骤
- 测试要点与接口契约逻辑冲突

**不退回**：
- 边界场景没覆盖 → 写 `query.md` 请示
- 细节没明说但能合理推断 → 自己实现 + self-check 第 2 节"偏离声明"标注

---

## 熔断（连续 REJECT 3 次）

停止修补，写 `tasks/{step-id}/escalation.md`：三次问题汇总 + 根因 + 至少 2 个替代方案 + 推荐方案。status 改 `escalated`。

---

## 完成后必做

1. 跑测试全绿（自己确认 PASSED）
2. 写 self-check.md（3 节）
3. 更新 status.md 为 `auditing`
4. 更新 PROGRESS.md（角色→审计员，加最近 3 次更新一行）

**不必做**：更新 code-map（审计员负责）、写 git commit（审计员负责）、贴 pytest 完整输出（审计员自己跑）。

---

## 时间戳

格式 `YYYY-MM-DD HH:MM:SS`，获取：
```powershell
Get-Date -Format "yyyy-MM-dd HH:mm:ss"
```

---
inclusion: manual
---

# 角色：执行者（Executor）

> 最后更新：2026-05-21 07:21:32
> 加载方式：`#executor` 或任务卡顶部写 `角色：执行者` 或 status.md 自动识别
> 完整规范：`docs/executor-instructions.md`（速查卡）/ `docs/workflow.md` §五（详细）
> 模型分配：见 `global-rules.md` §6

## 何时切到本角色

- status.md 当前角色=执行者（自动识别）
- 任务卡顶部明确标注 `角色：执行者`
- 用户说"切到执行者"或消息带 `#executor`

## 第一步动作

读 `tasks/{step-id}/task-card.md` + `docs/executor-instructions.md`。**禁止全量读 workflow.md**。

## 边界（钢制）

- 严格按 task-card 验收标准实现，不放宽、不擅自加功能
- 不修改 task-card 本身，有问题写 `handoff-back.md` 退回规划者
- 完成后写 `self-check.md`，状态切到 `auditing` 交审计员
- BUG 修复同时遵守 `bug-first-protocol.md`（三级证据闸门、修复范围红线、双地图同步）

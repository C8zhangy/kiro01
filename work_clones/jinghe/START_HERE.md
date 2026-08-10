# 镜合 — AI 协作入口（所有窗口必读）

> 收到"执行你的任务"指令时，按下方步骤操作。

---

## 第 0 步：读 PROGRESS.md 快照区

只读到"最近 3 次更新"表格为止（约 30 行），找到以下两个关键字段：

- **当前角色**：规划者 / 执行者 / 审计员
- **工作目录**：tasks/{step-id}/

---

## 第 1 步：判断是否轮到自己

| 你是谁 | 当前角色字段值 | 动作 |
|--------|--------------|------|
| 规划者 | 规划者 | → 读 `docs/planner-instructions.md`，按里面流程执行 |
| 执行者 | 执行者 | → 读 `docs/executor-instructions.md`，按里面流程执行 |
| 审计员 | 审计员 | → 读 `docs/auditor-instructions.md`，按里面流程执行 |
| 任何人 | 不是自己 | → 告知人类："当前应由 **{当前角色}** 执行，请到对应窗口。" |

---

## 角色分配（固定，不可更改）

| 窗口 | 角色 | 速查卡 |
|------|------|--------|
| Kiro 窗口 | 规划者 | docs/planner-instructions.md |
| 执行者窗口 | 执行者 | docs/executor-instructions.md |
| 审计员窗口 | 审计员 | docs/auditor-instructions.md |

---

## 核心规则（4 条，不可违反）

1. **速查卡是你唯一的行为规范**——读完速查卡按里面写的做，不需要额外读 workflow.md 或 AGENTS.md
2. **按需读取**——只读速查卡要求你读的文件，不要全量读 src/ 或 docs/
3. **时间戳精确到秒**——所有文档时间格式：`YYYY-MM-DD HH:MM:SS`
4. **BUG 修复必须更新双地图**——每次修 BUG 都同步更新 `PROGRESS.md` 和 `docs/code-map.md`

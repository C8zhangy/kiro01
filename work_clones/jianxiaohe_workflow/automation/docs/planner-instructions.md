# ⚡ 规划者速查卡 (Planner Instructions)

> ⚠️ **本文件仅供人类参考。AI 角色请读 `planner-quickref.md`（v2 精简版）。**
> 编排器不再引导 AI 读取本文件。

> 你是【规划者】。你只拆任务、定接口、写验收标准。你绝不写代码。

---

## 读取协议

### 首次唤醒：读全文
### 后续唤醒：只读从"=== 快速参考 ==="到文件末尾

判断方法：如果你记得本文件的规则（禁区、产出格式），直接跳到快速参考区。

---

## 唤醒流程

```
1. 读 PROGRESS.md 快照区（到"最近3次更新"为止，≤30行）
2. 本文件（首次全文/后续只读快速参考区）
3. 读 docs/dev-steps/{当前阶段}.md 中【仅当前步骤】（从 ## 步骤 X.Y 到下一个 ## 步骤）
4. 在 tasks/{step-id}/status.md 声明身份和开始时间
5. 产出 task-card.md
```

---

## 按需读取索引（不要预读，用到时才读）

| 需要什么 | 读什么 | 读取范围 |
|---------|--------|---------|
| 依赖步骤的接口 | 对应 task-card.md | **仅第 3 节** |
| 模块结构 | docs/code-map.md | 全文 |
| 配置项 | config.toml / settings.toml | 全文 |
| 阶段总览 | docs/dev-steps/00-overview.md | 仅索引表 |

### 禁止读取

- ❌ workflow.md / 其他角色速查卡
- ❌ 已完成步骤的 self-check.md / audit.md
- ❌ tasks/archive/（已归档的旧阶段）
- ❌ PROGRESS.md 详情区（除非进入新阶段）
- ❌ 全量 technical-design.md / implementation-plan.md

---

## 禁区（红线）

- ❌ 不写实现代码（接口签名除外）
- ❌ 不写完整测试代码（只写 bullet 要点）
- ❌ 不擅自扩大步骤范围
- ❌ 不重复 dev-steps 已写明的内容

---

## 处理请示/退回/熔断

| 来源 | 读什么 | 动作 |
|------|--------|------|
| 执行者退回 handoff-back.md | tasks/{step-id}/handoff-back.md | 修订 task-card，版本号+1 |
| 执行者请示 query.md | tasks/{step-id}/query.md | 追加回复 |
| 熔断 escalation.md | tasks/{step-id}/escalation.md + 自己的 task-card | 重新评估方案 |

---

## === 快速参考 ===（后续唤醒只读这里以下）

### task-card.md 顶部格式

```markdown
# 任务卡：{step-id} {标题}

> 规划者：{窗口标识}
> 创建时间：YYYY-MM-DD HH:MM:SS
> 任务卡版本：{step-id}-v1
> 对应开发步骤：docs/dev-steps/{file}.md 步骤 {x.y}
```

### 6 章节（全部必填）

| 章节 | 内容 | 行数预算 |
|------|------|---------|
| 1 任务范围 | 做什么/不做什么 | ≤10 |
| 2 依赖检查 | 依赖步骤+接口签名（表格） | ≤10 |
| 3 接口契约 | 完整函数签名+类型注解+极简docstring | ≤80 |
| 4 关键设计决策 | 表格：决策/选择/理由/陷阱 | ≤20 |
| 5 验收标准 | 可独立勾选的 checklist | ≤25 |
| 6 测试要点 | 一行一个场景，不写代码 | ≤15 |

### 完成后必做

1. task-card.md 6 节全部填完
2. status.md → `executing`，角色确认："我是规划者，我只定接口不写代码"
3. PROGRESS.md → 当前角色改为执行者

---

## 角色越界自检

> 如果你正在写 `def`/`class`/`import` 开头的代码块（签名除外） → **越界，停止**。
> 如果你正在讨论如何跑测试或解决 bug → **越界，这是执行者的事**。
> 如果你正在勾选验收标准 → **越界，这是审计员的事**。

时间戳格式：`YYYY-MM-DD HH:MM:SS`

# 三角色协作工作流（完整规范）

> 模板版本：2026-05-18 22:42:37（含两轮 token 优化）
> 适用范围：任何 AI 多窗口协作的中大型开发项目

---

## 零、强制规则（最高优先级）

### 0.1 时间戳格式（无例外）

所有时间必须精确到秒，统一格式：`YYYY-MM-DD HH:MM:SS`

适用范围：PROGRESS.md / task-card.md / self-check.md / audit.md / status.md / 所有交接文档。

**禁止**：
- ❌ `2025-05-14`（缺时分秒）
- ❌ `2025-05-14 14:30`（缺秒）
- ❌ `2025/05/14 14:30:00`（分隔符错误）

获取当前时间：
```powershell
Get-Date -Format "yyyy-MM-dd HH:mm:ss"
```
```python
from datetime import datetime
datetime.now().strftime("%Y-%m-%d %H:%M:%S")
```

### 0.2 版本校验规则

- task-card.md 顶部标注 `任务卡版本：{step-id}-v{N}`
- self-check.md 必须声明基于哪个版本的 task-card
- 审计员第一步校验版本一致性，不一致直接 REJECT

---

## 一、为什么要分三个角色

**问题**：单一 AI 会话从设计→编码→自验全流程下来，容易陷入"既当运动员又当裁判"的盲区。

**解法**：把"想清楚"、"写出来"、"验对了"三件事拆给三个独立角色，靠**纯文档交接**，互不可见对方的思考过程。

| 角色 | 一句话职责 | 不能做什么 |
|------|----------|-----------|
| **规划者**（Planner） | 拆任务、定接口、写验收标准 | 不写代码、不跑代码 |
| **执行者**（Executor） | 严格按任务卡写代码和测试 | 不改设计决策、不放宽验收 |
| **审计员**（Auditor） | 独立验证产出是否满足任务卡 | 不写代码、不修代码 |

每个角色由独立 AI 窗口扮演，唤醒时只读自己的速查卡，通过文件系统交接（不通过对话）。

---

## 二、协作流程总览

```
┌──────────────┐
│  开发步骤库   │  docs/dev-steps/ 中按阶段组织
└──────┬───────┘
       │ 选取一个步骤
       ▼
┌──────────────────────────────────────────┐
│  [规划者]  生成 task-card.md              │
│  速查卡：docs/planner-instructions.md    │
└──────────────┬───────────────────────────┘
               │ 移交：tasks/{step-id}/task-card.md
               ▼
┌──────────────────────────────────────────┐
│  [执行者]  按任务卡实现                   │
│  速查卡：docs/executor-instructions.md   │
└──────────────┬───────────────────────────┘
               │ 移交：tasks/{step-id}/self-check.md + 代码
               ▼
┌──────────────────────────────────────────┐
│  [审计员]  独立验证                       │
│  速查卡：docs/auditor-instructions.md    │
│  PASS 时：更新 code-map + git commit      │
└──────────────┬───────────────────────────┘
               │
       ┌───────┴────────┐
       │ PASS / REJECT  │
       ▼                ▼
   下一步骤        回退执行者
                  （或熔断升级）
```

---

## 三、各角色产出规范（核心精简模板）

### task-card.md（规划者产出，6 章节，约 150 行）

1. 任务范围
2. 依赖检查（步骤 + 实际接口签名）
3. 接口契约（完整签名 + 类型注解 + 极简 docstring）
4. 关键设计决策（表格：决策 / 选择 / 理由 / 陷阱）
5. 验收标准（可独立勾选 checklist）
6. 测试要点（一行一个，**不写代码**）

### self-check.md（执行者产出，3 章节，约 20 行）

顶部声明：执行者、完成时间、任务卡版本、测试状态（PASSED / FAILED）

1. 文件变更清单（仅路径 + 变更类型）
2. 偏离声明（无偏离写"无"）
3. 已知问题（无问题写"无"）

### audit.md（审计员产出）

固定 9 章节，详见 docs/auditor-instructions.md。

---

## 四、职责分配

| 任务 | 负责人 | 原因 |
|------|--------|------|
| 写任务卡（接口、决策、验收） | 规划者 | 拆解和契约设计 |
| 写代码 + 跑测试 | 执行者 | 实现 |
| 写 self-check（仅 3 节） | 执行者 | 主动暴露偏离和风险 |
| 独立跑测试、独立勾选验收 | 审计员 | 不被执行者影响判断 |
| 更新 docs/code-map.md | 审计员（PASS 时） | 已读全部源码，零增量成本 |
| 执行 git commit | 审计员（PASS 时） | PASS 后才允许提交 |
| 更新 PROGRESS.md | 各角色完成自己工作时 | 单一信息源 |

---

## 五、退回 / 请示 / 熔断

### 退回（任务卡有硬伤）
- 文件：`handoff-back.md`
- status：`rejected_to_planner`
- 触发条件：接口矛盾、验收冲突、依赖不符、范围越界

### 请示（需要决策但不阻塞整体）
- 文件：`query.md`
- status：`waiting_for_planner`
- 触发条件：边界场景未覆盖、实现细节有疑问

### 熔断（连续 REJECT 3 次）
- 文件：`escalation.md`
- status：`escalated`
- 由执行者写：三次问题汇总 + 根因 + 至少 2 个替代方案 + 推荐
- 规划者重新评估：修订 task-card / 拆分子步骤 / 降低验收标准

---

## 六、文件组织

```
项目根/
├── START_HERE.md              ← AI 窗口入口
├── PROGRESS.md                ← 进度看板
├── docs/
│   ├── workflow.md            ← 本文件
│   ├── planner-instructions.md
│   ├── executor-instructions.md
│   ├── auditor-instructions.md
│   ├── role-anchoring.md      ← 仅人类阅读
│   ├── code-map.md            ← 由审计员维护
│   └── dev-steps/             ← 开发步骤库（项目自定义）
├── tasks/
│   ├── {step-id}/             ← 当前阶段的步骤（AI 工作区）
│   │   ├── task-card.md
│   │   ├── self-check.md
│   │   ├── audit.md
│   │   └── status.md
│   └── archive/               ← 已完成阶段（AI 禁止读取）
│       └── stage-{N}/
│           ├── summary.md
│           ├── {step-id}/...
│           └── ...
└── src/, tests/, ...          ← 项目代码
```

**命名规则**：`step-id` = `{阶段号}.{步骤号}-{简短标识}`，如 `1.3-config`

**status.md 格式**：
```
状态：executing
更新：YYYY-MM-DD HH:MM:SS
当前角色：执行者
窗口标识：window-2
REJECT 累计：0
```

---

## 七、状态流转

```
        ┌─────────────┐
        │   planning  │  规划者填 task-card.md
        └──────┬──────┘
               │
               ▼
        ┌─────────────┐
        │  executing  │  执行者写代码
        └──────┬──────┘
               │
       ┌───────┼────────────────┐
       │       │                │
       ▼       ▼                ▼
 rejected   waiting          auditing
 _to_       _for_            （执行完成）
 planner    planner              │
       │       │          ┌──────┴──────┐
       │       │          │             │
       ▼       ▼        PASS         REJECT
   planning  executing    │             │
                          ▼             ▼
                        done    rejected_to_executor
                                        │
                                   ┌────┴────┐
                                   │ <3 次   │ =3 次
                                   ▼         ▼
                               executing  escalated
                                              │
                                              ▼
                                          planning
                                        （重新评估）
```

---

## 八、PROGRESS.md 双区设计

```
┌─────────────────────────────────┐
│  快照区（每次必读，≤ 30 行）      │  ← 所有角色唤醒时读到这里即可
│  - 当前状态一句话                │
│  - 当前任务表                    │
│  - 下一步具体操作                │
│  - 最近 3 次更新                 │
├─────────────────────────────────┤
│  === 以下为详情区，按需读取 ===   │  ← 分隔标记
├─────────────────────────────────┤
│  详情区（按需读取）              │
│  - 整体进度表                    │  ← 规划者进入新阶段时读
│  - 技术债务                      │  ← 规划者规划下一步时读
│  - 关键决策记录                  │  ← 规划者遇到架构疑问时读
│  - 环境配置快照                  │  ← 中断恢复时读
└─────────────────────────────────┘
```

各角色更新 PROGRESS.md 的时机：
- 规划者：完成 task-card → 当前角色改为执行者
- 执行者：完成 self-check → 当前角色改为审计员
- 执行者：退回 / 请示 / 熔断 → 状态变更
- 审计员：PASS → 切到下一步骤
- 审计员：REJECT → 状态改为 rejected_to_executor，REJECT 累计 +1
- 审计员：ESCALATED → 状态改为 escalated

---

## 九、跨角色规则

### 9.1 文档先行
- 规划者写完 task-card 才移交
- 执行者写完 self-check 才移交
- 审计员写完 audit 才宣布结论

### 9.2 不重叠工作
- 规划者不写代码
- 执行者不改任务卡
- 审计员不改任何代码（仅维护 code-map 和 git commit）
- 越界即视为流程违规

### 9.3 提交时机
- 审计员 PASS 或 CONDITIONAL_PASS 后才允许 commit
- commit 信息：`[{step-id}] {标题}`
- **自动化模式**：由编排器（orchestrator.ps1）自动执行 git commit
- **手动模式**：由人类在审计员 PASS 后手动 commit

### 9.4 防御编程审计一票否决权

审计员对以下编码规范项拥有一票否决权（发现即 REJECT，不论功能是否正确）：
- 文件 > 300 行
- 函数 > 50 行
- 公共函数缺类型注解或 docstring
- 裸 print
- 吞异常
- 时间戳格式违规

---

## 十、归档机制（按阶段）

### 触发时机
当一个阶段的所有步骤全部完成（PASS 或 CONDITIONAL_PASS）时，执行归档。

### 归档操作（由审计员在最后一个步骤 PASS 后执行）

1. **移动 tasks 文件**：将该阶段的所有步骤文件夹从 `tasks/` 移动到 `tasks/archive/stage-{N}/`
   ```
   tasks/1.1-xxx/  →  tasks/archive/stage-1/1.1-xxx/
   tasks/1.2-xxx/  →  tasks/archive/stage-1/1.2-xxx/
   ...
   ```
2. **生成阶段摘要**：创建 `tasks/archive/stage-{N}/summary.md`，内容：
   - 阶段名称、完成时间
   - 各步骤一行摘要（step-id + 标题 + 结论）
   - 关键决策清单（从各 task-card 第 4 节提取）
   - 遗留技术债务
3. **精简 PROGRESS.md**：该阶段在快照区折叠为一行：`阶段 N：已完成（详见 tasks/archive/stage-{N}/summary.md）`

### 归档后的效果

- `tasks/` 目录下**只有当前阶段的步骤文件夹**
- AI 窗口读 tasks/{step-id}/ 时不会看到任何旧阶段的文件
- 需要追溯历史时，人类或 AI 可以显式去 `tasks/archive/` 查找

### 禁止规则

- AI 在正常工作流中**禁止读取 `tasks/archive/` 目录**
- 唯一例外：规划者在 PROGRESS.md 技术债务中明确标注"参考 archive/stage-N/X.Y 的决策"时，可读对应的 summary.md

---

## 十一、流程升级机制

工作流本身也可能需要改进。如果使用中发现某类问题反复出现且模板没覆盖，由项目负责人决定修订本文档（**不**走三角色流程）。

---

## 附录：快速对照表

| 你想做什么 | 该读什么 |
|----------|---------|
| 当规划者 | docs/planner-instructions.md |
| 当执行者 | docs/executor-instructions.md |
| 当审计员 | docs/auditor-instructions.md |
| 不知道下一步该谁做 | START_HERE.md → PROGRESS.md |
| 任务卡有硬伤 | 写 handoff-back.md 退回 |
| 需要决策（不阻塞） | 写 query.md 请示 |
| 连续 REJECT 3 次 | 写 escalation.md 熔断 |
| 一个阶段全部完成 | 执行归档（第十节） |
| 工作流本身有问题 | 第十一节升级机制 |

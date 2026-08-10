# 三角色自动化编排器

## 架构

```
orchestrator.ps1
    │
    ├── 读取 dev-steps/stages-index.json（步骤索引）
    │
    ├── 逐步骤执行：
    │   ├── 规划师 (kiro-cli opus-4.6) → task-card.md
    │   ├── 执行者 (codex gpt-5.5 / kiro-cli sonnet-4.6) → 代码 + self-check.md
    │   └── 审计员 (codebuddy glm-5.1) → audit.md + code-map更新
    │
    └── 阶段完成 → 自动归档到 tasks/archive/stage-N/
```

## Token 节省策略

每个角色的 prompt 只包含：
1. **角色身份**（1行）
2. **必读文件索引表**（路径 + 读取范围 + 用途）
3. **禁止读取清单**
4. **输出要求**

AI 自己按索引表去读文件，不在 prompt 里传文件内容。

## 每角色每次只接触

| 角色 | 读什么 | 不读什么 |
|------|--------|---------|
| 规划师 | planner-quickref.md + PROGRESS.md(快照区) + dev-steps(当前步骤段落) + code-map | planner-instructions.md全文/其他步骤/archive/workflow.md |
| 执行者 | executor-quickref.md + task-card(当前步骤) + code-map + audit.md第9节(返工时) | executor-instructions.md全文/dev-steps/其他步骤/archive |
| 审计员 | auditor-quickref.md + task-card + self-check + 源码 | auditor-instructions.md全文/dev-steps/其他步骤/archive |

## 归档机制

- 阶段内所有步骤 PASS 后，自动：
  1. 移动 `tasks/1.x-*/` → `tasks/archive/stage-1/`
  2. 生成 `tasks/archive/stage-1/summary.md`
- 归档后 AI 禁止读取 archive 目录

## 文件结构

```
automation/                        ← 自包含工作目录
├── orchestrator.ps1
├── config.json
├── README.md
├── PROGRESS.md                    ← 进度看板（保留最近3次更新）
├── START_HERE.md
├── logs/
└── docs/
    ├── planner-instructions.md
    ├── planner-quickref.md
    ├── executor-instructions.md
    ├── executor-quickref.md
    ├── auditor-instructions.md
    ├── auditor-quickref.md
    ├── code-map.md
    ├── role-anchoring.md
    ├── workflow.md
    └── dev-steps/
        ├── stages-index.json      ← 步骤索引（编排器读取）
        └── stage-1-xxx.md         ← 阶段详细需求（规划师读取）

tasks/
├── {step-id}/                     ← 当前活跃步骤
│   ├── status.md
│   ├── task-card.md
│   ├── self-check.md
│   └── audit.md
└── archive/                       ← 已归档（AI禁读）
    └── stage-N/
        ├── summary.md
        └── {step-id}/...
```

## 用法

```powershell
# 单步骤
.\orchestrator.ps1 -StepId "1.1-infra" -StepTitle "基建模块"

# 全量（按 stages-index.json 顺序）
.\orchestrator.ps1 -RunAll

# 试运行
.\orchestrator.ps1 -RunAll -DryRun

# 强制指定执行者
.\orchestrator.ps1 -StepId "1.6-retrieve" -StepTitle "检索" -ForceExecutor kiro
```

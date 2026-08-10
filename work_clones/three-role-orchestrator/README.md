# 三角色自动化编排器 (Three-Role Orchestrator)

<div align="center">

[![GitHub stars](https://img.shields.io/github/stars/mountopjh/three-role-orchestrator?style=flat-square)](https://github.com/mountopjh/three-role-orchestrator/stargazers)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Author](https://img.shields.io/badge/Author-mountopjh-blue.svg)](https://github.com/mountopjh)

</div>

---


> AI 多角色协作开发框架 — 规划师 → 执行者 → 审计员，全自动闭环

## 概述

三角色编排器将软件开发流程拆分为三个独立 AI 角色，通过文件系统交接，实现"想清楚 → 写出来 → 验对了"的自动化闭环：

| 角色 | 职责 | 默认模型 |
|------|------|---------|
| **规划师** (Planner) | 拆任务、定接口、写验收标准 | Claude Opus 4.6 |
| **执行者** (Executor) | 严格按任务卡写代码和测试 | GPT 5.5 / Claude Sonnet 4.6 |
| **审计员** (Auditor) | 独立验证产出是否满足任务卡 | GLM 5.1 |

每个角色由独立 AI 会话扮演，互不可见对方的思考过程，靠纯文档交接。

## 核心特性

- **状态机驱动**：16 种状态 + 合法转移校验，断点续跑
- **防卡壳控制**：超时检测、心跳监控、失败分类、自动恢复策略
- **智能路由**：根据任务复杂度自动选择执行者（GPT vs Sonnet）
- **审计闭环**：REJECT 自动生成 fix_prompt，执行者无需人工介入即可返工
- **熔断机制**：连续 3 次 REJECT 自动升级为 NEED_HUMAN
- **Watchdog 独立监控**：即使编排器挂了也能发现问题
- **Token 优化**：编排器预提取内容片段，AI 不读无关文件
- **自动归档**：阶段完成后自动归档，保持工作区整洁

## 工作流程

```
┌──────────────┐
│  开发步骤库   │  docs/dev-steps/ 中按阶段组织
└──────┬───────┘
       │
       ▼
┌──────────────────────────────────────────┐
│  [规划师]  生成 task-card.md（6节）       │
└──────────────┬───────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────┐
│  [执行者]  按任务卡实现 + self-check.md   │
└──────────────┬───────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────┐
│  [审计员]  独立验证 → PASS / REJECT       │
└──────────────┬───────────────────────────┘
               │
       ┌───────┴────────┐
       ▼                ▼
   下一步骤        回退执行者（≤3次）
                        │
                        ▼ (3次)
                    NEED_HUMAN
```

## 快速开始

### 前置条件

- PowerShell 5.1+（推荐 pwsh 7+）
- 至少一个 AI CLI 工具：
  - `kiro-cli`（Kiro IDE 自带）
  - `codex`（OpenAI Codex CLI）
  - `codebuddy`（CodeBuddy CLI）
- Git

### 部署

1. 克隆本仓库到你的项目中作为 `automation/` 目录：

```powershell
git clone https://github.com/mountopjh/three-role-orchestrator.git automation
```

或者直接复制：

```powershell
Copy-Item -Recurse path\to\three-role-orchestrator\ YourProject\automation\
```

2. 编辑步骤索引 `automation/docs/dev-steps/stages-index.json`：

```json
{
  "steps": [
    { "id": "1.1-auth", "title": "认证模块", "stage": 1, "source": "stage-1-core.md", "complexity": 2 },
    { "id": "1.2-db", "title": "数据库层", "stage": 1, "source": "stage-1-core.md", "complexity": 3 }
  ]
}
```

3. 在 `automation/docs/dev-steps/` 下创建对应的阶段需求文件。

### 运行

```powershell
# 全量运行
pwsh -File .\automation\orchestrator.ps1 -RunAll

# 试运行（只生成 prompt，不调用 AI）
pwsh -File .\automation\orchestrator.ps1 -RunAll -DryRun

# 单步骤
pwsh -File .\automation\orchestrator.ps1 -StepId "1.1-auth" -StepTitle "认证模块"

# 恢复中断
pwsh -File .\automation\orchestrator.ps1 -Resume "1.1-auth"

# BUG 修复模式
pwsh -File .\automation\orchestrator.ps1 -Mode bugfix
pwsh -File .\automation\orchestrator.ps1 -BugId "BUG-001"

# 强制指定执行者
pwsh -File .\automation\orchestrator.ps1 -RunAll -ForceExecutor kiro
```

### 辅助命令

```powershell
# 查看需要人工介入的任务
pwsh -File .\automation\resume.ps1 -List

# 恢复卡住的任务
pwsh -File .\automation\resume.ps1 -TaskId "1.1-auth" -State "CODING"
```

## 目录结构

```
automation/                     ← 编排器根目录
├── orchestrator.ps1            ← 主编排器入口
├── resume.ps1                  ← 任务恢复工具
├── config.json                 ← 角色/模型/工作流配置
├── watchdog-config.json        ← 监控阈值配置
├── START_HERE.md               ← AI 窗口入口（手动模式）
├── PROGRESS.md                 ← 进度看板（自动维护）
├── SETUP.md                    ← 详细部署指南
├── modules/                    ← 核心模块
│   ├── state_manager.ps1       ← 状态机（status.json 读写）
│   ├── agent_runner.ps1        ← 统一 Agent 调用器（超时/心跳）
│   ├── failure_classifier.ps1  ← 失败分类与恢复策略
│   ├── prompt_builder.ps1      ← Prompt 构建器
│   ├── report_writer.ps1       ← 报告生成器
│   └── watchdog.ps1            ← 独立监控进程
├── docs/                       ← 角色指令与规范
│   ├── planner-quickref.md     ← 规划师速查卡
│   ├── executor-quickref.md    ← 执行者速查卡
│   ├── auditor-quickref.md     ← 审计员速查卡
│   ├── workflow.md             ← 完整工作流规范
│   ├── context-management.md   ← Token 优化策略
│   ├── role-anchoring.md       ← 角色锚定（防越界）
│   ├── code-map.md             ← 模块索引（审计员维护）
│   ├── bugfix/                 ← BUG 修复工作流
│   └── dev-steps/              ← 开发步骤定义
│       ├── stages-index.json   ← 步骤索引（编排器读取）
│       └── stage-*.md          ← 阶段需求文档
└── logs/                       ← 运行日志（自动创建）
```

运行后项目根目录会自动生成：

```
YourProject/
├── automation/                 ← 编排器
├── tasks/                      ← 活跃任务工作区
│   ├── {step-id}/
│   │   ├── status.json         ← 状态机
│   │   ├── task-card.md        ← 规划师产出
│   │   ├── self-check.md       ← 执行者产出
│   │   ├── audit.md            ← 审计员产出
│   │   └── heartbeat.json      ← 心跳监控
│   └── archive/                ← 已归档阶段
├── src/                        ← 你的源码
└── tests/                      ← 你的测试
```

## 状态机

编排器使用 16 种状态管理任务生命周期：

```
PENDING → PLANNING → PLAN_READY → CODING → CODE_DONE → REVIEWING
                                                            │
                                              ┌─────────────┼─────────────┐
                                              ▼             ▼             ▼
                                        REVIEW_PASSED  REVIEW_REJECTED  FAILED
                                              │             │
                                              ▼             ▼
                                            DONE         FIXING → CODE_DONE
                                                            │ (3次)
                                                            ▼
                                                        NEED_HUMAN
```

## 失败恢复策略

| 失败类型 | 自动处理 | 人工介入条件 |
|---------|---------|-------------|
| TIMEOUT | 缩小任务范围重试 | 超时 3 次 |
| NO_OUTPUT | 追加强约束提示词 | 无输出 3 次 |
| NO_FILE_CHANGE | 要求只处理指定文件 | 无变化 3 次 |
| TEST_FAILED | 生成 fix_prompt 修复 | 修复 3 次仍失败 |
| REVIEW_REJECTED | 生成 fix_prompt 返工 | 拒绝 3 次 |
| AUTH_ERROR | — | 立即人工介入 |
| PROCESS_EXITED | 切换 Agent 重试 | 异常 3 次 |

## 与 Kiro IDE 集成

本编排器设计为与 Kiro IDE 配合使用。推荐配置 Hook 实现超时自动接管：

```json
{
  "name": "Timeout Takeover",
  "version": "1.0.0",
  "when": {
    "type": "fileCreated",
    "patterns": ["automation/timeout_signal.json"]
  },
  "then": {
    "type": "askAgent",
    "prompt": "编排器超时，请读取 automation/timeout_signal.json 中的指令，接管完成任务。"
  }
}
```

## 自定义

### 更换模型

编辑 `config.json` 中的 `roles` 配置：

```json
"roles": {
  "planner": { "tool": "kiro-cli", "model": "claude-opus-4.6" },
  "executor": {
    "primary": { "tool": "codex", "model": "gpt-5.5" },
    "secondary": { "tool": "kiro-cli", "model": "claude-sonnet-4.6" }
  },
  "auditor": { "tool": "codebuddy", "model": "glm-5.1" }
}
```

### 调整阈值

编辑 `watchdog-config.json`：

```json
{
  "thresholds": {
    "no_output_sec": 300,
    "no_file_change_sec": 600,
    "hard_timeout_sec": 900
  }
}
```

## 手动模式（无编排器）

也可以不用编排器，手动在三个 AI 窗口中协作：

1. 每个窗口打开时粘贴对应角色声明（见 `docs/role-anchoring.md`）
2. 用 `【角色：XX】执行你的任务。` 格式唤醒
3. AI 读 `START_HERE.md` → `PROGRESS.md` → 自己的速查卡 → 执行

## License

MIT

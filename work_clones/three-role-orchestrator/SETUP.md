# 三角色自动化编排器 — 独立部署指南

> 本目录是三角色开发编排器的**完整独立副本**，可直接复制到任何项目中使用。

---

## 快速部署（3 步）

### 1. 复制到目标项目

将本文件夹（`three-role-orchestrator`）复制到目标项目根目录，并重命名为 `automation`：

```powershell
Copy-Item -Recurse .\three-role-orchestrator\ D:\YourProject\automation\
```

最终结构：
```
D:\YourProject\
├── automation\          ← 本目录
│   ├── orchestrator.ps1
│   ├── resume.ps1
│   ├── config.json
│   ├── modules\
│   ├── docs\
│   └── ...
├── tasks\               ← 编排器自动创建
├── src\                 ← 你的源码
└── tests\               ← 你的测试
```

### 2. 配置步骤索引

编辑 `automation/docs/dev-steps/stages-index.json`，定义你的开发步骤：

```json
{
  "steps": [
    { "id": "1.1-auth", "title": "认证模块", "stage": 1, "source": "stage-1-core.md", "complexity": 2 },
    { "id": "1.2-db", "title": "数据库层", "stage": 1, "source": "stage-1-core.md", "complexity": 3 }
  ]
}
```

然后在 `automation/docs/dev-steps/` 下创建对应的阶段需求文件（如 `stage-1-core.md`）。

### 3. 确保 CLI 工具可用

编排器依赖以下 CLI 工具（至少需要一个）：

| 工具 | 角色 | 安装 |
|------|------|------|
| `kiro-cli` | 规划师 + 辅执行者 | Kiro IDE 自带 |
| `codex` | 主执行者 | `npm install -g @openai/codex` |
| `codebuddy` | 审计员 | CodeBuddy 插件 CLI |

如果只有 `kiro-cli`，可以用 `-ForceExecutor kiro` 参数让所有角色都用 Kiro。

---

## 使用方法

```powershell
# 进入项目根目录
cd D:\YourProject

# 全量运行（按 stages-index.json 顺序）
pwsh -File .\automation\orchestrator.ps1 -RunAll

# 试运行（只生成 prompt，不调用 AI）
pwsh -File .\automation\orchestrator.ps1 -RunAll -DryRun

# 单步骤
pwsh -File .\automation\orchestrator.ps1 -StepId "1.1-auth" -StepTitle "认证模块"

# 恢复中断的步骤
pwsh -File .\automation\orchestrator.ps1 -Resume "1.1-auth"

# BUG 修复模式（需要 tasks/bugs.md）
pwsh -File .\automation\orchestrator.ps1 -Mode bugfix
pwsh -File .\automation\orchestrator.ps1 -BugId "BUG-001"

# 强制指定执行者
pwsh -File .\automation\orchestrator.ps1 -RunAll -ForceExecutor kiro

# 查看需要人工介入的任务
pwsh -File .\automation\resume.ps1 -List

# 恢复卡住的任务
pwsh -File .\automation\resume.ps1 -TaskId "1.1-auth" -State "CODING"
```

---

## 路径自动检测

所有脚本使用 `$PSScriptRoot` 自动检测路径，**无需手动配置项目路径**。

约定：
- `automation/` 目录必须位于项目根目录下
- 项目根 = `automation/` 的父目录
- `tasks/` 目录与 `automation/` 同级

---

## 在 Kiro IDE 中使用

本编排器设计为与 Kiro IDE 配合使用：

1. 用 Kiro 打开目标项目
2. 在终端中运行编排器命令
3. 编排器会自动调用 `kiro-cli` 执行规划和编码任务
4. 超时时会写入 `timeout_signal.json`，可配合 Kiro Hook 自动接管

### 推荐的 Kiro Hook 配置

在 `.kiro/hooks/` 下创建：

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

---

## 自定义配置

编辑 `config.json` 可调整：
- 各角色使用的模型
- 最大 REJECT 次数
- 上下文管理策略
- Token 预算

编辑 `watchdog-config.json` 可调整：
- 心跳检测间隔
- 超时阈值
- 重试上限

---

## 文件说明

| 文件 | 用途 |
|------|------|
| `orchestrator.ps1` | 主编排器入口 |
| `resume.ps1` | 任务恢复工具 |
| `config.json` | 角色/模型/工作流配置 |
| `watchdog-config.json` | 监控阈值配置 |
| `START_HERE.md` | AI 窗口入口（手动模式用） |
| `PROGRESS.md` | 进度看板 |
| `modules/` | 编排器核心模块 |
| `docs/` | 角色指令、工作流规范 |
| `docs/dev-steps/` | 项目开发步骤定义 |

---

## 前置条件

- PowerShell 5.1+ (推荐 pwsh 7+)
- 至少一个 AI CLI 工具（kiro-cli / codex / codebuddy）
- Git（用于自动 commit）

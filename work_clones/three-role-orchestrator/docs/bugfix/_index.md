# BUG 修复工作流 — 入口索引

> 本文件是 BUG 修复的唯一入口。先分诊，再按级别读取对应文件。

## 分诊（10秒判断）

```
新 BUG 进来
  │
  ├─ 根因明确、单文件、1-3行改动？
  │     → L1：读 level-1-direct.md
  │
  ├─ 知道在哪个模块，需确认具体位置，涉及2-3文件？
  │     → L2：读 level-2-dialog.md
  │
  └─ 根因不明 / 涉及4+模块 / 需设计决策 / 需审计记录？
        → L3：读 level-3-orchestrator.md
```

## 分诊信号速查

| 信号 | L1 | L2 | L3 |
|------|----|----|-----|
| 错误信息 | 明确指向某行 | 指向某模块 | 无明确错误/静默失败 |
| 涉及文件 | 1个 | 2-3个 | 4+个 |
| 修复信心 | "我知道改哪" | "大概知道" | "不确定根因" |

## 文件索引

| 文件 | 用途 | 谁读 | 何时读 |
|------|------|------|--------|
| `_index.md`（本文件） | 分诊入口 | 所有角色 | 每次 BUG 修复开始时 |
| `level-1-direct.md` | L1 直接修流程 | 人/Kiro | 分诊结果为 L1 |
| `level-2-dialog.md` | L2 对话式修复流程 | 人/Kiro | 分诊结果为 L2 |
| `level-3-orchestrator.md` | L3 编排器全流程 | 编排器 | 分诊结果为 L3 |
| `methods-locate.md` | 根因定位方法论（6种） | Kiro/规划师 | 定位困难时按需查阅 |
| `methods-verify.md` | 验证清单+修改原则 | 所有角色 | 修改完成后验证时 |
| `templates-l3.md` | L3 三角色 prompt 模板 | 编排器脚本 | 编排器构建 prompt 时 |

## 问题发现（主动巡检）

除了被动等待用户反馈，可以主动扫描日志发现潜在问题：

```powershell
# 扫描今天的日志
.\scripts\scan-errors.ps1

# 扫描最近3天，输出报告文件
.\scripts\scan-errors.ps1 -Days 3 -OutputFile report.md -Verbose
```

发现新问题后录入 `tasks/bugs.md` 并标记 `[待修]`。

## Kiro 对话中修 BUG

在 Kiro 聊天中输入 `#bugfix-rules` 引用 steering 文件，AI 会自动按 L1/L2 流程执行。

## 规则

- **不要一次读所有文件**。按分诊结果只读对应级别的文件。
- 定位方法论（`methods-locate.md`）只在"不知道根因在哪"时才读。
- 验证清单（`methods-verify.md`）只在修改完成准备验证时才读。
- L3 模板（`templates-l3.md`）只有编排器脚本在构建 prompt 时才读。

# 人工介入报告

> 生成时间：2026-05-24 07:20:39

## 基本信息

| 项 | 值 |
|----|-----|
| task_id | 6.1-pipeline |
| 当前状态 | NEED_HUMAN |
| 当前 Agent | orchestrator |
| 失败类型 | MAX_RETRIES_EXCEEDED |
| 失败原因 | 连续 3 次被审计拒绝 |
| 已重试次数 | 3 |

## 最近输出摘要

```

```

## 最近修改的文件

（无文件变化）

## 测试日志摘要

（无测试日志）

## 审计日志摘要

（无审计记录）

## 建议处理步骤

1. 阅读下方日志摘要和失败原因
2. 手动处理问题
3. 修改 status.json 中 state 为合适状态（CODING/FIXING/PENDING）
4. 重新运行 orchestrator.ps1 -RunAll

## 恢复方法

编辑 `tasks/6.1-pipeline/status.json`，将 `state` 改为目标状态，然后运行：

```powershell
pwsh -ExecutionPolicy Bypass -File ".\automation\orchestrator.ps1" -RunAll
```

编排器会自动从修改后的状态继续执行。

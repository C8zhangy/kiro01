#Requires -Version 5.1
<#
.SYNOPSIS
    报告生成器 — NEED_HUMAN 时生成人工介入报告
#>

function Write-HumanReport {
    <#
    .SYNOPSIS 当任务进入 NEED_HUMAN 时生成 human_report.md
    #>
    param(
        [Parameter(Mandatory)][string]$TaskDir,
        [Parameter(Mandatory)][string]$TaskId,
        [string]$State = "NEED_HUMAN",
        [string]$Agent = "",
        [string]$FailureType = "",
        [string]$FailureReason = "",
        [int]$RetryCount = 0,
        [string]$StdoutTail = "",
        [string[]]$RecentFiles = @(),
        [string]$TestLog = "",
        [string]$AuditSummary = ""
    )
    $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $resumeHint = switch ($FailureType) {
        "AUTH_ERROR"   { "1. 执行对应 agent 的登录/切换账号命令`n2. 修改 status.json 中 state 为上一有效状态`n3. 重新运行 orchestrator.ps1 -RunAll" }
        "TIMEOUT"      { "1. 检查网络和 agent 服务状态`n2. 考虑手动拆分任务或降低复杂度`n3. 修改 status.json state → CODING/FIXING`n4. 重新运行编排器" }
        "REVIEW_REJECTED" { "1. 阅读 audit.md 中的具体问题`n2. 手动修复或调整 task-card`n3. 修改 status.json state → CODING`n4. 重新运行编排器" }
        default        { "1. 阅读下方日志摘要和失败原因`n2. 手动处理问题`n3. 修改 status.json 中 state 为合适状态（CODING/FIXING/PENDING）`n4. 重新运行 orchestrator.ps1 -RunAll" }
    }

    $content = @"
# 人工介入报告

> 生成时间：$now

## 基本信息

| 项 | 值 |
|----|-----|
| task_id | $TaskId |
| 当前状态 | $State |
| 当前 Agent | $Agent |
| 失败类型 | $FailureType |
| 失败原因 | $FailureReason |
| 已重试次数 | $RetryCount |

## 最近输出摘要

``````
$StdoutTail
``````

## 最近修改的文件

$(if ($RecentFiles.Count -gt 0) { ($RecentFiles | ForEach-Object { "- $_" }) -join "`n" } else { "（无文件变化）" })

## 测试日志摘要

$(if ($TestLog) { "``````n${TestLog}`n``````" } else { "（无测试日志）" })

## 审计日志摘要

$(if ($AuditSummary) { $AuditSummary } else { "（无审计记录）" })

## 建议处理步骤

$resumeHint

## 恢复方法

编辑 ``tasks/$TaskId/status.json``，将 ``state`` 改为目标状态，然后运行：

``````powershell
pwsh -ExecutionPolicy Bypass -File ".\automation\orchestrator.ps1" -RunAll
``````

编排器会自动从修改后的状态继续执行。
"@
    $reportPath = Join-Path $TaskDir "human_report.md"
    Set-Content -Path $reportPath -Value $content -Encoding utf8NoBOM
    Write-Host "  [!] 已生成人工介入报告: tasks/$TaskId/human_report.md" -ForegroundColor Magenta

    # 写故障信号文件（触发 IDE Hook）
    $signalPath = Join-Path (Split-Path $TaskDir -Parent | Split-Path -Parent) "automation\fault_signal.json"
    $signal = [ordered]@{ task_id = $TaskId; state = $State; agent = $Agent; failure_type = $FailureType; failure_reason = $FailureReason; retry_count = $RetryCount; time = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") }
    $signal | ConvertTo-Json -Depth 3 | Set-Content -Path $signalPath -Encoding utf8NoBOM

    return $reportPath
}

function Write-FinalReport {
    <#
    .SYNOPSIS 任务完成时生成 final_report.md
    #>
    param(
        [Parameter(Mandatory)][string]$TaskDir,
        [Parameter(Mandatory)][string]$TaskId,
        [string]$Title = "",
        [string]$Executor = "",
        [int]$TotalRetries = 0,
        [string]$Duration = "",
        [string[]]$ChangedFiles = @()
    )
    $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $content = @"
# 完成报告：$TaskId $Title

> 完成时间：$now
> 执行者：$Executor
> 总重试次数：$TotalRetries
> 总耗时：$Duration

## 变更文件

$(if ($ChangedFiles.Count -gt 0) { ($ChangedFiles | ForEach-Object { "- $_" }) -join "`n" } else { "（见 self-check.md）" })

## 审计结果

PASS

## 状态

DONE
"@
    Set-Content -Path (Join-Path $TaskDir "final_report.md") -Value $content -Encoding utf8NoBOM
}

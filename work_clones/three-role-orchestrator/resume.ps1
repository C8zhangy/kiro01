#Requires -Version 5.1
<#
.SYNOPSIS
    快速恢复工具 — 将 NEED_HUMAN/FAILED 任务恢复到可执行状态
.USAGE
    .\resume.ps1 -TaskId "5.2-intake-panel"                    # 恢复到 CODING
    .\resume.ps1 -TaskId "5.2-intake-panel" -State "FIXING"    # 恢复到指定状态
    .\resume.ps1 -List                                         # 列出所有需要人工介入的任务
#>
param(
    [string]$TaskId,
    [string]$State = "CODING",
    [switch]$List
)

# 自动检测项目根目录
$AutomationDir = Split-Path $PSScriptRoot -Parent  # 如果 resume.ps1 在 automation/ 下
if ((Split-Path $PSScriptRoot -Leaf) -eq "three-role-orchestrator" -or (Split-Path $PSScriptRoot -Leaf) -eq "automation") {
    $AutomationDir = $PSScriptRoot
}
$ProjectRoot = Split-Path $AutomationDir -Parent
$TasksDir = Join-Path $ProjectRoot "tasks"
$ModulesDir = Join-Path $AutomationDir "modules"

. (Join-Path $ModulesDir "state_manager.ps1")

if ($List) {
    Write-Host "`n需要人工介入的任务：`n" -ForegroundColor Cyan
    $taskDirs = Get-ChildItem $TasksDir -Directory | Where-Object { $_.Name -match "^\d+\." }
    $found = $false
    foreach ($dir in $taskDirs) {
        $status = Get-TaskStatus -TaskDir $dir.FullName
        if ($status -and $status.state -in @("NEED_HUMAN", "FAILED", "BLOCKED")) {
            $found = $true
            Write-Host "  [$($dir.Name)] state=$($status.state) | failure=$($status.failure_type) | retries=$($status.retry_count)" -ForegroundColor Yellow
            if ($status.failure_reason) {
                Write-Host "    原因: $($status.failure_reason)" -ForegroundColor Gray
            }
            $reportPath = Join-Path $dir.FullName "human_report.md"
            if (Test-Path $reportPath) {
                Write-Host "    报告: tasks\$($dir.Name)\human_report.md" -ForegroundColor Gray
            }
            Write-Host ""
        }
    }
    if (-not $found) { Write-Host "  无需要人工介入的任务 ✓" -ForegroundColor Green }
    exit 0
}

if (-not $TaskId) {
    Write-Host "用法: .\resume.ps1 -TaskId <step-id> [-State <target-state>]" -ForegroundColor Yellow
    Write-Host "      .\resume.ps1 -List" -ForegroundColor Yellow
    exit 1
}

$taskDir = Join-Path $TasksDir $TaskId
if (-not (Test-Path $taskDir)) {
    Write-Host "任务目录不存在: $taskDir" -ForegroundColor Red
    exit 1
}

$status = Get-TaskStatus -TaskDir $taskDir
if (-not $status) {
    Write-Host "无 status.json" -ForegroundColor Red
    exit 1
}

Write-Host "当前状态: $($status.state) (failure=$($status.failure_type), retries=$($status.retry_count))" -ForegroundColor Gray
Write-Host "恢复到: $State" -ForegroundColor Cyan

# 重置 retry_count 并清除错误信息
Set-TaskState -TaskDir $taskDir -NewState $State -Agent "human" -Reason "人工恢复"
$status = Get-TaskStatus -TaskDir $taskDir
$status.failure_type = $null
$status.failure_reason = $null
$status.next_action = $null
$status.retry_count = 0
$status | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $taskDir "status.json") -Encoding utf8NoBOM

Write-Host "✓ 已恢复。运行以下命令继续：" -ForegroundColor Green
Write-Host "  pwsh -File .\automation\orchestrator.ps1 -RunAll" -ForegroundColor White

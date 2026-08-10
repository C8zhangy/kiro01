#Requires -Version 5.1
<#
.SYNOPSIS
    Watchdog 监督器 — 独立进程，周期性扫描任务状态
.DESCRIPTION
    每 30 秒扫描所有活动任务，检测卡住/超时/无输出/无文件变化。
    即使编排器挂了，watchdog 也能发现问题并生成报告。
.USAGE
    pwsh -File ".\automation\modules\watchdog.ps1"
    pwsh -File ".\automation\modules\watchdog.ps1" -Once   # 只扫描一次
#>

param(
    [switch]$Once,
    [int]$IntervalSec = 30,
    [int]$NoOutputThresholdSec = 300,    # 5分钟无输出告警
    [int]$NoFileChangeThresholdSec = 600, # 10分钟无文件变化告警
    [int]$HardTimeoutSec = 900            # 15分钟硬超时
)

# 自动检测项目根目录：modules/ 的父目录是 automation/，再上一层是项目根
$AutomationDir = Split-Path $PSScriptRoot -Parent
$ProjectRoot = Split-Path $AutomationDir -Parent
$TasksDir = Join-Path $ProjectRoot "tasks"
$LogDir = Join-Path $AutomationDir "logs"

# 加载依赖模块
$modulesDir = $PSScriptRoot
. (Join-Path $modulesDir "state_manager.ps1")
. (Join-Path $modulesDir "failure_classifier.ps1")
. (Join-Path $modulesDir "report_writer.ps1")

function Write-WatchdogLog {
    param([string]$Message, [string]$Level = "INFO")
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $line = "[$ts] [WATCHDOG] [$Level] $Message"
    $color = switch($Level) { "ERROR" { "Red" }; "WARN" { "Yellow" }; "OK" { "Green" }; default { "Gray" } }
    Write-Host $line -ForegroundColor $color
    $logFile = Join-Path $LogDir "watchdog_$(Get-Date -Format 'yyyyMMdd').log"
    Add-Content -Path $logFile -Value $line -Encoding utf8NoBOM
}

function Scan-ActiveTasks {
    <#
    .SYNOPSIS 扫描所有活动任务目录
    #>
    $results = @()
    if (-not (Test-Path $TasksDir)) { return $results }

    $taskDirs = Get-ChildItem $TasksDir -Directory | Where-Object { $_.Name -match "^\d+\." }
    foreach ($dir in $taskDirs) {
        $statusPath = Join-Path $dir.FullName "status.json"
        $heartbeatPath = Join-Path $dir.FullName "heartbeat.json"

        # 读取状态
        $status = $null
        if (Test-Path $statusPath) {
            try { $status = Get-Content $statusPath -Raw -Encoding utf8 | ConvertFrom-Json } catch { }
        }
        if (-not $status) { continue }

        # 跳过已终结状态
        $terminalStates = @("DONE", "FAILED", "NEED_HUMAN", "REVIEW_PASSED")
        if ($status.state -in $terminalStates) { continue }

        # 读取 heartbeat
        $heartbeat = $null
        if (Test-Path $heartbeatPath) {
            try { $heartbeat = Get-Content $heartbeatPath -Raw -Encoding utf8 | ConvertFrom-Json } catch { }
        }

        # 跳过编排器已停止的情况（heartbeat 超过 30 分钟未更新 → 编排器已退出）
        if ($heartbeat -and $heartbeat.last_heartbeat_at) {
            try {
                $lastHb = [datetime]::Parse($heartbeat.last_heartbeat_at)
                $sinceHb = ((Get-Date) - $lastHb).TotalSeconds
                if ($sinceHb -gt 1800) { continue }
            } catch { }
        }

        $results += @{
            TaskId    = $dir.Name
            TaskDir   = $dir.FullName
            Status    = $status
            Heartbeat = $heartbeat
        }
    }
    return $results
}

function Check-TaskHealth {
    <#
    .SYNOPSIS 检查单个任务的健康状况
    #>
    param($TaskInfo)

    $status = $TaskInfo.Status
    $hb = $TaskInfo.Heartbeat
    $taskId = $TaskInfo.TaskId
    $taskDir = $TaskInfo.TaskDir
    $now = Get-Date
    $issues = @()

    # 活动状态（应该有 agent 在执行）
    $activeStates = @("PLANNING", "CODING", "REVIEWING", "FIXING", "TESTING")
    if ($status.state -notin $activeStates) { return $issues }

    # 检查 heartbeat
    if ($hb) {
        $lastHb = [datetime]::Parse($hb.last_heartbeat_at)
        $sinceLast = ($now - $lastHb).TotalSeconds

        # 心跳超时
        if ($sinceLast -gt $HardTimeoutSec) {
            $issues += @{
                type    = "TIMEOUT"
                message = "heartbeat 已 $([int]$sinceLast) 秒未更新（硬超时 ${HardTimeoutSec}s）"
                severity = "critical"
            }
        } elseif ($sinceLast -gt $NoOutputThresholdSec) {
            $issues += @{
                type    = "NO_OUTPUT"
                message = "heartbeat 已 $([int]$sinceLast) 秒未更新"
                severity = "warning"
            }
        }

        # 检查 heartbeat 中的状态
        if ($hb.state -in @("TIMEOUT", "AUTH_ERROR", "NEED_CONFIRMATION")) {
            $issues += @{
                type    = $hb.state
                message = "heartbeat 报告状态: $($hb.state)"
                severity = "critical"
            }
        }
    } else {
        # 无 heartbeat 文件但状态为活动 — 可能是旧流程
        if ($status.updated_at) {
            $lastUpdate = [datetime]::Parse($status.updated_at)
            $sinceUpdate = ($now - $lastUpdate).TotalSeconds
            if ($sinceUpdate -gt $HardTimeoutSec) {
                $issues += @{
                    type    = "TIMEOUT"
                    message = "status.json 已 $([int]$sinceUpdate) 秒未更新，无 heartbeat"
                    severity = "critical"
                }
            }
        }
    }

    # 检查文件变化（仅执行状态）
    if ($status.state -in @("CODING", "FIXING") -and $status.last_file_change_at) {
        $lastFileChange = [datetime]::Parse($status.last_file_change_at)
        $sinceFileChange = ($now - $lastFileChange).TotalSeconds
        if ($sinceFileChange -gt $NoFileChangeThresholdSec) {
            $issues += @{
                type    = "NO_FILE_CHANGE"
                message = "执行中但已 $([int]$sinceFileChange) 秒无文件变化"
                severity = "warning"
            }
        }
    }

    return $issues
}

function Show-Dashboard {
    <#
    .SYNOPSIS 输出可观测面板
    #>
    param($Tasks)
    $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Write-Host ""
    Write-Host "═══════════════════ WATCHDOG 状态面板 ═══════════════════" -ForegroundColor Cyan
    Write-Host "  扫描时间: $now" -ForegroundColor Gray
    Write-Host ""

    if ($Tasks.Count -eq 0) {
        Write-Host "  无活动任务" -ForegroundColor Green
    }

    foreach ($t in $Tasks) {
        $state = $t.Status.state
        $agent = $t.Status.current_agent
        $retries = $t.Status.retry_count
        $color = switch -Wildcard ($state) {
            "CODING"   { "Yellow" }
            "FIXING"   { "Yellow" }
            "REVIEW*"  { "Cyan" }
            "PLAN*"    { "DarkCyan" }
            "TEST*"    { "Magenta" }
            default    { "White" }
        }
        Write-Host "  [$($t.TaskId)] $state | agent=$agent | retries=$retries" -ForegroundColor $color

        # 显示 heartbeat 摘要
        if ($t.Heartbeat) {
            $elapsed = ""
            if ($t.Heartbeat.started_at) {
                $started = [datetime]::Parse($t.Heartbeat.started_at)
                $elapsed = ((Get-Date) - $started).ToString("hh\:mm\:ss")
            }
            Write-Host "    heartbeat: $($t.Heartbeat.state) | 运行 $elapsed" -ForegroundColor Gray
        }
    }
    Write-Host ""
    Write-Host "═══════════════════════════════════════════════════════" -ForegroundColor Cyan
}

# ============================================================
# 主循环
# ============================================================
Write-WatchdogLog "Watchdog 启动 (间隔=${IntervalSec}s, 无输出=${NoOutputThresholdSec}s, 硬超时=${HardTimeoutSec}s)"

do {
    $tasks = Scan-ActiveTasks
    Show-Dashboard -Tasks $tasks

    foreach ($t in $tasks) {
        $issues = Check-TaskHealth -TaskInfo $t
        foreach ($issue in $issues) {
            Write-WatchdogLog "$($t.TaskId): [$($issue.type)] $($issue.message)" $( if ($issue.severity -eq "critical") { "ERROR" } else { "WARN" } )

            # 严重问题自动处理
            if ($issue.severity -eq "critical") {
                $strategy = Get-FailureStrategy -FailureType $issue.type -RetryCount $t.Status.retry_count -MaxRetries $t.Status.max_retries
                Write-WatchdogLog "$($t.TaskId): 策略=$($strategy.action) | $($strategy.reason)" "WARN"

                if ($strategy.action -eq "need_human") {
                    # 生成人工介入报告
                    $tail = if ($t.Heartbeat) { $t.Heartbeat.stdout_tail } else { "" }
                    Write-HumanReport -TaskDir $t.TaskDir -TaskId $t.TaskId `
                        -Agent $t.Status.current_agent `
                        -FailureType $issue.type `
                        -FailureReason $issue.message `
                        -RetryCount $t.Status.retry_count `
                        -StdoutTail $tail
                    # 写故障信号（触发 IDE Hook）
                    $signalPath = Join-Path $ProjectRoot "automation\fault_signal.json"
                    $signal = [ordered]@{ task_id = $t.TaskId; failure_type = $issue.type; failure_reason = $issue.message; source = "watchdog"; time = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") }
                    $signal | ConvertTo-Json -Depth 3 | Set-Content -Path $signalPath -Encoding utf8NoBOM
                    # 更新状态
                    Set-TaskState -TaskDir $t.TaskDir -NewState "NEED_HUMAN" `
                        -Agent "watchdog" -Reason $issue.message `
                        -FailureType $issue.type -FailureReason $issue.message
                    Write-WatchdogLog "$($t.TaskId): → NEED_HUMAN (fault_signal.json 已写入)" "ERROR"
                }
            }
        }
    }

    if (-not $Once) {
        Start-Sleep -Seconds $IntervalSec
    }
} while (-not $Once)

if ($Once) {
    Write-WatchdogLog "单次扫描完成"
}

#Requires -Version 5.1
<#
.SYNOPSIS
    Watchdog 监督器 — 独立进程，周期性扫描任务状态
.USAGE
    pwsh -File ".\automation\modules\watchdog.ps1"
    pwsh -File ".\automation\modules\watchdog.ps1" -Once
#>

param(
    [switch]$Once,
    [int]$IntervalSec = 30,
    [int]$NoOutputThresholdSec = 300,
    [int]$NoFileChangeThresholdSec = 600,
    [int]$HardTimeoutSec = 900
)

$AutomationDir = Split-Path $PSScriptRoot -Parent
$ProjectRoot = Split-Path $AutomationDir -Parent
$TasksDir = Join-Path $ProjectRoot "tasks"
$LogDir = Join-Path $AutomationDir "logs"

if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }

$modulesDir = $PSScriptRoot
. (Join-Path $modulesDir "state_manager.ps1")
. (Join-Path $modulesDir "failure_classifier.ps1")
. (Join-Path $modulesDir "report_writer.ps1")

# 加载配置（如有）
$configPath = Join-Path $ProjectRoot "watchdog-config.json"
if (Test-Path $configPath) {
    $cfg = Get-Content $configPath -Raw -Encoding utf8 | ConvertFrom-Json
    if ($cfg.interval_sec) { $IntervalSec = $cfg.interval_sec }
    if ($cfg.thresholds) {
        if ($cfg.thresholds.no_output_sec) { $NoOutputThresholdSec = $cfg.thresholds.no_output_sec }
        if ($cfg.thresholds.no_file_change_sec) { $NoFileChangeThresholdSec = $cfg.thresholds.no_file_change_sec }
        if ($cfg.thresholds.hard_timeout_sec) { $HardTimeoutSec = $cfg.thresholds.hard_timeout_sec }
    }
}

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
    $results = @()
    if (-not (Test-Path $TasksDir)) { return $results }

    $taskDirs = Get-ChildItem $TasksDir -Directory | Where-Object { $_.Name -match "^\d+\.|^BUG-" }
    foreach ($dir in $taskDirs) {
        $statusPath = Join-Path $dir.FullName "status.json"
        $heartbeatPath = Join-Path $dir.FullName "heartbeat.json"

        $status = $null
        if (Test-Path $statusPath) {
            try { $status = Get-Content $statusPath -Raw -Encoding utf8 | ConvertFrom-Json } catch { }
        }
        if (-not $status) { continue }

        $terminalStates = @("DONE", "FAILED", "NEED_HUMAN", "REVIEW_PASSED")
        if ($status.state -in $terminalStates) { continue }

        $heartbeat = $null
        if (Test-Path $heartbeatPath) {
            try { $heartbeat = Get-Content $heartbeatPath -Raw -Encoding utf8 | ConvertFrom-Json } catch { }
        }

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
    param($TaskInfo)

    $status = $TaskInfo.Status
    $hb = $TaskInfo.Heartbeat
    $taskId = $TaskInfo.TaskId
    $taskDir = $TaskInfo.TaskDir
    $now = Get-Date
    $issues = @()

    $activeStates = @("PLANNING", "CODING", "REVIEWING", "FIXING", "TESTING")
    if ($status.state -notin $activeStates) { return $issues }

    if ($hb) {
        $lastHb = [datetime]::Parse($hb.last_heartbeat_at)
        $sinceLast = ($now - $lastHb).TotalSeconds

        if ($sinceLast -gt $HardTimeoutSec) {
            $issues += @{ type = "TIMEOUT"; message = "heartbeat 已 $([int]$sinceLast) 秒未更新（硬超时 ${HardTimeoutSec}s）"; severity = "critical" }
        } elseif ($sinceLast -gt $NoOutputThresholdSec) {
            $issues += @{ type = "NO_OUTPUT"; message = "heartbeat 已 $([int]$sinceLast) 秒未更新"; severity = "warning" }
        }

        if ($hb.state -in @("TIMEOUT", "AUTH_ERROR", "NEED_CONFIRMATION")) {
            $issues += @{ type = $hb.state; message = "heartbeat 报告状态: $($hb.state)"; severity = "critical" }
        }
    } else {
        if ($status.updated_at) {
            $lastUpdate = [datetime]::Parse($status.updated_at)
            $sinceUpdate = ($now - $lastUpdate).TotalSeconds
            if ($sinceUpdate -gt $HardTimeoutSec) {
                $issues += @{ type = "TIMEOUT"; message = "status.json 已 $([int]$sinceUpdate) 秒未更新，无 heartbeat"; severity = "critical" }
            }
        }
    }

    if ($status.state -in @("CODING", "FIXING") -and $status.last_file_change_at) {
        $lastFileChange = [datetime]::Parse($status.last_file_change_at)
        $sinceFileChange = ($now - $lastFileChange).TotalSeconds
        if ($sinceFileChange -gt $NoFileChangeThresholdSec) {
            $issues += @{ type = "NO_FILE_CHANGE"; message = "执行中但已 $([int]$sinceFileChange) 秒无文件变化"; severity = "warning" }
        }
    }

    return $issues
}

function Show-Dashboard {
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

# 主循环
Write-WatchdogLog "Watchdog 启动 (间隔=${IntervalSec}s, 无输出=${NoOutputThresholdSec}s, 硬超时=${HardTimeoutSec}s)"

do {
    $tasks = Scan-ActiveTasks
    Show-Dashboard -Tasks $tasks

    foreach ($t in $tasks) {
        $issues = Check-TaskHealth -TaskInfo $t
        foreach ($issue in $issues) {
            Write-WatchdogLog "$($t.TaskId): [$($issue.type)] $($issue.message)" $( if ($issue.severity -eq "critical") { "ERROR" } else { "WARN" } )

            if ($issue.severity -eq "critical") {
                $strategy = Get-FailureStrategy -FailureType $issue.type -RetryCount $t.Status.retry_count -MaxRetries $t.Status.max_retries
                Write-WatchdogLog "$($t.TaskId): 策略=$($strategy.action) | $($strategy.reason)" "WARN"

                if ($strategy.action -eq "need_human") {
                    $tail = if ($t.Heartbeat) { $t.Heartbeat.stdout_tail } else { "" }
                    Write-HumanReport -TaskDir $t.TaskDir -TaskId $t.TaskId `
                        -Agent $t.Status.current_agent `
                        -FailureType $issue.type `
                        -FailureReason $issue.message `
                        -RetryCount $t.Status.retry_count `
                        -StdoutTail $tail
                    $signalPath = Join-Path $ProjectRoot "fault_signal.json"
                    if (Test-Path $signalPath) { Remove-Item $signalPath -Force; Start-Sleep -Milliseconds 200 }
                    $signal = [ordered]@{ task_id = $t.TaskId; failure_type = $issue.type; failure_reason = $issue.message; source = "watchdog"; time = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") }
                    $signal | ConvertTo-Json -Depth 3 | Set-Content -Path $signalPath -Encoding utf8NoBOM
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

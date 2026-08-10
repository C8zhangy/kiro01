#Requires -Version 5.1
<#
.SYNOPSIS
    统一 Agent 运行器 — 封装所有 CLI 调用，提供超时/心跳/日志/失败检测
.DESCRIPTION
    替代编排器中直接调用 CLI 的方式，提供：
    - 统一超时控制
    - heartbeat.json 实时更新
    - stdout/stderr 捕获与日志
    - 卡住关键词检测
    - 失败分类
#>

# 卡住/错误关键词检测模式（使用更精确的短语避免误报）
$script:AuthKeywords = @(
    "token expired", "rate.limit", "rate limit", "quota exceeded",
    "unauthorized", "403 Forbidden", "401 Unauthorized", "credential",
    "请登录", "额度已用完", "认证失败", "TOKEN 可能已用完",
    "exceeded your current quota", "billing", "insufficient_quota"
)
$script:ConfirmKeywords = @(
    "y/n", "press enter", "continue?",
    "Are you sure", "proceed?", "[Y/N]"
)

# 默认超时（秒）
$script:DefaultTimeouts = @{
    planner  = 420   # 7分钟
    executor = 900   # 15分钟
    auditor  = 420   # 7分钟
}

function Invoke-Agent {
    <#
    .SYNOPSIS 统一 Agent 调用入口
    .PARAMETER Role 角色名：planner / executor / auditor
    .PARAMETER Cli CLI 可执行文件路径
    .PARAMETER CliArgs CLI 参数数组
    .PARAMETER Prompt 输入 prompt 内容
    .PARAMETER TaskDir 任务目录（用于写 heartbeat）
    .PARAMETER TaskId 任务 ID
    .PARAMETER TimeoutSec 超时秒数（可选，默认按角色）
    .PARAMETER Label 日志标签
    #>
    param(
        [Parameter(Mandatory)][string]$Role,
        [Parameter(Mandatory)][string]$Cli,
        [Parameter(Mandatory)][string[]]$CliArgs,
        [Parameter(Mandatory)][string]$Prompt,
        [Parameter(Mandatory)][string]$TaskDir,
        [string]$TaskId = "",
        [int]$TimeoutSec = 0,
        [string]$Label = ""
    )

    if (-not $Label) { $Label = $Role }
    if ($TimeoutSec -le 0) { $TimeoutSec = $script:DefaultTimeouts[$Role] }
    if (-not $TimeoutSec) { $TimeoutSec = 600 }

    # 准备 prompt 文件
    $promptFile = Join-Path $env:TEMP "agent_prompt_$(Get-Random).md"
    Set-Content -Path $promptFile -Value $Prompt -Encoding utf8NoBOM

    # 初始化 heartbeat
    $heartbeat = Initialize-Heartbeat -TaskDir $TaskDir -TaskId $TaskId -Agent $Label
    $heartbeatPath = Join-Path $TaskDir "heartbeat.json"

    # 记录开始时间
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $startTime = Get-Date -Format "yyyy-MM-dd HH:mm:ss"

    Write-Host "  [$Label] 调用中..." -NoNewline -ForegroundColor DarkCyan

    # 用 Job 执行，支持超时
    $job = Start-Job -ScriptBlock {
        param($promptPath, $cli, $args_)
        [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
        $OutputEncoding = [System.Text.Encoding]::UTF8
        Get-Content $promptPath -Raw | & $cli @args_ 2>&1
    } -ArgumentList $promptFile, $Cli, $CliArgs

    # 等待 Job 完成，同时更新 heartbeat
    $completed = $false
    $output = $null
    $lastCheck = Get-Date
    $heartbeatInterval = 30  # 每30秒更新一次

    while (-not $completed) {
        $waitResult = $job | Wait-Job -Timeout $heartbeatInterval
        if ($waitResult) {
            $completed = $true
            $output = Receive-Job $job
        } else {
            # 检查是否总超时
            if ($sw.Elapsed.TotalSeconds -ge $TimeoutSec) {
                # 超时
                Stop-Job $job -ErrorAction SilentlyContinue
                $sw.Stop()
                Update-Heartbeat -Path $heartbeatPath -State "TIMEOUT" -StdoutTail "(timeout after ${TimeoutSec}s)"
                Remove-Job $job -Force -ErrorAction SilentlyContinue
                Remove-Item $promptFile -Force -ErrorAction SilentlyContinue

                $elapsed = $sw.Elapsed.ToString("mm\:ss")
                Write-Host " 超时 (${elapsed})" -ForegroundColor Yellow

                # 写超时信号文件，触发 Kiro Hook 接管
                Write-TimeoutSignal -TaskDir $TaskDir -TaskId $TaskId -Role $Role -TimeoutSec $TimeoutSec

                return @{
                    Success     = $false
                    ExitCode    = -1
                    Output      = $null
                    Elapsed     = $elapsed
                    FailureType = "TIMEOUT"
                    Reason      = "超过 ${TimeoutSec} 秒未完成"
                }
            }
            # 更新 heartbeat
            Update-Heartbeat -Path $heartbeatPath -State "running" -StdoutTail "(waiting...)"
        }
    }

    $sw.Stop()
    $elapsed = $sw.Elapsed.ToString("mm\:ss")
    Remove-Job $job -Force -ErrorAction SilentlyContinue
    Remove-Item $promptFile -Force -ErrorAction SilentlyContinue

    # 处理输出
    $outputText = if ($output -is [array]) { $output -join "`n" } else { "$output" }
    $exitCode = 0  # Job 模式下难以获取准确 exit code，通过输出判断

    # 检测失败关键词
    $failureType = $null
    $failureReason = $null

    if (-not $output -or $outputText.Trim().Length -eq 0) {
        $failureType = "NO_OUTPUT"
        $failureReason = "Agent 无任何输出"
    } else {
        # 检测认证错误
        foreach ($kw in $script:AuthKeywords) {
            if ($outputText -match [regex]::Escape($kw)) {
                $failureType = "AUTH_ERROR"
                $failureReason = "检测到认证/额度关键词: $kw"
                break
            }
        }
        # 检测等待确认
        if (-not $failureType) {
            foreach ($kw in $script:ConfirmKeywords) {
                if ($outputText -match [regex]::Escape($kw)) {
                    $failureType = "NEED_CONFIRMATION"
                    $failureReason = "Agent 可能在等待确认: $kw"
                    break
                }
            }
        }
    }

    # 更新 heartbeat 最终状态
    $finalState = if ($failureType) { $failureType } else { "completed" }
    $tailLines = ($outputText -split "`n" | Select-Object -Last 5) -join "`n"
    Update-Heartbeat -Path $heartbeatPath -State $finalState -StdoutTail $tailLines

    # 写 execution_log.md
    Write-ExecutionLog -TaskDir $TaskDir -Label $Label -Elapsed $elapsed -Output $outputText -FailureType $failureType

    # 终端显示
    if ($failureType) {
        Write-Host " $failureType (${elapsed})" -ForegroundColor Red
    } else {
        Write-Host " 完成 (${elapsed})" -ForegroundColor Green
    }

    return @{
        Success     = (-not $failureType)
        ExitCode    = $exitCode
        Output      = $output
        OutputText  = $outputText
        Elapsed     = $elapsed
        FailureType = $failureType
        Reason      = $failureReason
    }
}

function Invoke-CodexAgent {
    <#
    .SYNOPSIS 专用 Codex 调用器（带超时 + 文件检测兜底）
    #>
    param(
        [Parameter(Mandatory)][string]$Prompt,
        [Parameter(Mandatory)][string]$TaskDir,
        [Parameter(Mandatory)][string]$ProjectRoot,
        [string]$TaskId = "",
        [int]$TimeoutSec = 600
    )

    $promptFile = Join-Path $env:TEMP "codex_$(Get-Random).md"
    Set-Content -Path $promptFile -Value $Prompt -Encoding utf8NoBOM
    $heartbeatPath = Join-Path $TaskDir "heartbeat.json"
    Initialize-Heartbeat -TaskDir $TaskDir -TaskId $TaskId -Agent "codex-gpt-5.5"

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    Write-Host "  [执行者/codex] 调用中..." -NoNewline -ForegroundColor DarkCyan

    $job = Start-Job -ScriptBlock {
        param($pFile, $root)
        [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
        $OutputEncoding = [System.Text.Encoding]::UTF8
        Get-Content $pFile -Raw | codex exec -m gpt-5.5 -s danger-full-access -C $root --skip-git-repo-check 2>&1
    } -ArgumentList $promptFile, $ProjectRoot

    # 等待，每 30 秒更新心跳
    $completed = $false
    $output = $null
    while (-not $completed) {
        $waitResult = $job | Wait-Job -Timeout 30
        if ($waitResult) {
            $completed = $true
            $output = Receive-Job $job
        } else {
            if ($sw.Elapsed.TotalSeconds -ge $TimeoutSec) {
                Stop-Job $job -ErrorAction SilentlyContinue
                # 超时兜底：检查 self-check 是否已生成
                $selfCheckPath = Join-Path $TaskDir "self-check.md"
                if (Test-Path $selfCheckPath) {
                    $scContent = Get-Content $selfCheckPath -Raw -Encoding utf8
                    if ($scContent -notmatch "（应由执行者生成）") {
                        $sw.Stop()
                        $elapsed = $sw.Elapsed.ToString("mm\:ss")
                        Write-Host " 超时但产出有效 (${elapsed})" -ForegroundColor Yellow
                        Update-Heartbeat -Path $heartbeatPath -State "timeout-but-completed"
                        Remove-Job $job -Force -ErrorAction SilentlyContinue
                        Remove-Item $promptFile -Force -ErrorAction SilentlyContinue
                        return @{ Success = $true; ExitCode = 0; Output = "timeout-but-completed"; Elapsed = $elapsed; FailureType = $null }
                    }
                }
                $sw.Stop()
                $elapsed = $sw.Elapsed.ToString("mm\:ss")
                Write-Host " 超时 (${elapsed})" -ForegroundColor Yellow
                Update-Heartbeat -Path $heartbeatPath -State "TIMEOUT"
                Remove-Job $job -Force -ErrorAction SilentlyContinue
                Remove-Item $promptFile -Force -ErrorAction SilentlyContinue
                return @{ Success = $false; ExitCode = -1; Output = $null; Elapsed = $elapsed; FailureType = "TIMEOUT"; Reason = "超过 ${TimeoutSec}s" }
            }
            Update-Heartbeat -Path $heartbeatPath -State "running"
        }
    }

    $sw.Stop()
    $elapsed = $sw.Elapsed.ToString("mm\:ss")
    Remove-Job $job -Force -ErrorAction SilentlyContinue
    Remove-Item $promptFile -Force -ErrorAction SilentlyContinue

    $outputText = if ($output -is [array]) { $output -join "`n" } else { "$output" }

    # 检测失败
    $failureType = $null
    if (-not $output -or $outputText.Trim().Length -eq 0) {
        $failureType = "NO_OUTPUT"
    } else {
        foreach ($kw in $script:AuthKeywords) {
            if ($outputText -match [regex]::Escape($kw)) { $failureType = "AUTH_ERROR"; break }
        }
    }

    if ($failureType) {
        Write-Host " $failureType (${elapsed})" -ForegroundColor Red
    } else {
        Write-Host " 完成 (${elapsed})" -ForegroundColor Green
    }

    Update-Heartbeat -Path $heartbeatPath -State $(if ($failureType) { $failureType } else { "completed" })
    Write-ExecutionLog -TaskDir $TaskDir -Label "codex" -Elapsed $elapsed -Output $outputText -FailureType $failureType

    return @{
        Success     = (-not $failureType)
        ExitCode    = 0
        Output      = $output
        OutputText  = $outputText
        Elapsed     = $elapsed
        FailureType = $failureType
        Reason      = if ($failureType) { "codex $failureType" } else { $null }
    }
}

# --- Heartbeat 函数 ---

function Initialize-Heartbeat {
    param([string]$TaskDir, [string]$TaskId, [string]$Agent)
    $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $hb = [ordered]@{
        task_id             = $TaskId
        agent               = $Agent
        pid                 = $PID
        state               = "starting"
        started_at          = $now
        last_output_at      = $null
        last_file_change_at = $null
        last_heartbeat_at   = $now
        stdout_tail         = ""
        stderr_tail         = ""
    }
    $path = Join-Path $TaskDir "heartbeat.json"
    $hb | ConvertTo-Json -Depth 3 | Set-Content -Path $path -Encoding utf8NoBOM
    return $hb
}

function Update-Heartbeat {
    param([string]$Path, [string]$State = "running", [string]$StdoutTail = "")
    if (-not (Test-Path $Path)) { return }
    try {
        $hb = Get-Content $Path -Raw -Encoding utf8 | ConvertFrom-Json
        $hb.state = $State
        $hb.last_heartbeat_at = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
        if ($StdoutTail) { $hb.stdout_tail = $StdoutTail.Substring(0, [Math]::Min(500, $StdoutTail.Length)) }
        $hb | ConvertTo-Json -Depth 3 | Set-Content -Path $Path -Encoding utf8NoBOM
    } catch { }
}

# --- 日志函数 ---

function Write-ExecutionLog {
    param([string]$TaskDir, [string]$Label, [string]$Elapsed, [string]$Output, [string]$FailureType)
    $logPath = Join-Path $TaskDir "execution_log.md"
    $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $lines = $Output -split "`n"
    $snippet = if ($lines.Count -le 20) { $Output } else {
        (($lines | Select-Object -First 8) -join "`n") + "`n... (共$($lines.Count)行) ...`n" + (($lines | Select-Object -Last 8) -join "`n")
    }
    $entry = @"

---
## $Label @ $now (耗时: $Elapsed)
$(if ($FailureType) { "**失败类型: $FailureType**`n" })
``````
$snippet
``````
"@
    Add-Content -Path $logPath -Value $entry -Encoding utf8NoBOM
}


# --- 超时信号函数 ---

function Write-TimeoutSignal {
    <#
    .SYNOPSIS 超时时写信号文件，触发 Kiro Hook 接管
    #>
    param(
        [string]$TaskDir,
        [string]$TaskId,
        [string]$Role = "executor",
        [int]$TimeoutSec = 900
    )
    # 自动检测项目根目录
    $AutomationDir = Split-Path $PSScriptRoot -Parent
    $ProjectRoot = Split-Path $AutomationDir -Parent
    $signalPath = Join-Path $AutomationDir "timeout_signal.json"

    # 收集已修改的文件（超时前 agent 可能已写入部分）
    $srcDir = Join-Path $ProjectRoot "src"
    $recentFiles = @()
    if (Test-Path $srcDir) {
        $cutoff = (Get-Date).AddSeconds(-$TimeoutSec)
        $recentFiles = Get-ChildItem $srcDir -Recurse -File |
            Where-Object { $_.LastWriteTime -gt $cutoff } |
            ForEach-Object { $_.FullName.Replace($ProjectRoot + "\", "") } |
            Select-Object -First 20
    }

    $signal = [ordered]@{
        task_id        = $TaskId
        task_dir       = $TaskDir
        role           = $Role
        timeout_sec    = $TimeoutSec
        partial_files  = $recentFiles
        task_card      = Join-Path $TaskDir "task-card.md"
        time           = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
        action         = "kiro_takeover"
        instructions   = "读取 task-card，检查 partial_files 中已有代码的完成度，继续完成未完成部分，写 self-check.md，更新 status.json state=CODE_DONE"
    }
    $signal | ConvertTo-Json -Depth 3 | Set-Content -Path $signalPath -Encoding utf8NoBOM
    Write-Host "  [!] 超时信号已写入: automation/timeout_signal.json" -ForegroundColor Magenta
}

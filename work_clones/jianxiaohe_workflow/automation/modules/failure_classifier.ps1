#Requires -Version 5.1
<#
.SYNOPSIS
    失败分类器 — 根据 failure_type 决定下一步处理策略
#>

function Get-FailureStrategy {
    <#
    .SYNOPSIS 根据失败类型返回处理策略
    .RETURNS hashtable: { action, reason, can_retry, escalate }
      action: "retry" / "retry_with_constraint" / "shrink_task" / "switch_agent" / "need_human" / "abort"
    #>
    param(
        [Parameter(Mandatory)][string]$FailureType,
        [int]$RetryCount = 0,
        [int]$MaxRetries = 3
    )

    $exceeded = ($RetryCount -ge $MaxRetries)

    switch ($FailureType) {
        "TIMEOUT" {
            if ($exceeded) {
                return @{ action = "need_human"; reason = "超时 ${MaxRetries} 次，需人工介入"; can_retry = $false; escalate = $true }
            }
            return @{ action = "shrink_task"; reason = "超时，尝试缩小任务范围后重试"; can_retry = $true; escalate = $false }
        }
        "NO_OUTPUT" {
            if ($exceeded) {
                return @{ action = "need_human"; reason = "无输出 ${MaxRetries} 次"; can_retry = $false; escalate = $true }
            }
            return @{ action = "retry_with_constraint"; reason = "无输出，追加强约束提示词重试"; can_retry = $true; escalate = $false }
        }
        "NO_FILE_CHANGE" {
            if ($exceeded) {
                return @{ action = "need_human"; reason = "执行无文件变化 ${MaxRetries} 次"; can_retry = $false; escalate = $true }
            }
            return @{ action = "retry_with_constraint"; reason = "无文件变化，要求执行者只处理 expected_files"; can_retry = $true; escalate = $false }
        }
        "TEST_FAILED" {
            if ($exceeded) {
                return @{ action = "need_human"; reason = "测试修复 ${MaxRetries} 次仍失败"; can_retry = $false; escalate = $true }
            }
            return @{ action = "retry"; reason = "测试失败，生成 fix_prompt 交给执行者修复"; can_retry = $true; escalate = $false }
        }
        "REVIEW_REJECTED" {
            if ($exceeded) {
                return @{ action = "need_human"; reason = "审计拒绝 ${MaxRetries} 次"; can_retry = $false; escalate = $true }
            }
            return @{ action = "retry"; reason = "审计拒绝，生成修复任务交给执行者"; can_retry = $true; escalate = $false }
        }
        "NEED_CONFIRMATION" {
            return @{ action = "need_human"; reason = "Agent 在等待人工确认"; can_retry = $false; escalate = $true }
        }
        "AUTH_ERROR" {
            return @{ action = "need_human"; reason = "认证/额度/登录问题，不自动重试"; can_retry = $false; escalate = $true }
        }
        "PROMPT_DRIFT" {
            if ($exceeded) {
                return @{ action = "need_human"; reason = "输出偏离任务 ${MaxRetries} 次"; can_retry = $false; escalate = $true }
            }
            return @{ action = "retry_with_constraint"; reason = "输出与任务无关，丢弃并重新生成更严格 prompt"; can_retry = $true; escalate = $false }
        }
        "PROCESS_EXITED_WITH_ERROR" {
            if ($exceeded) {
                return @{ action = "need_human"; reason = "进程异常退出 ${MaxRetries} 次"; can_retry = $false; escalate = $true }
            }
            return @{ action = "switch_agent"; reason = "进程异常，尝试切换 agent"; can_retry = $true; escalate = $false }
        }
        "INVALID_AGENT_OUTPUT" {
            if ($RetryCount -ge 2) {
                return @{ action = "need_human"; reason = "输出格式错误无法修复"; can_retry = $false; escalate = $true }
            }
            return @{ action = "retry_with_constraint"; reason = "输出格式错误，要求重新输出合法内容"; can_retry = $true; escalate = $false }
        }
        "MAX_RETRIES_EXCEEDED" {
            return @{ action = "need_human"; reason = "已达最大重试次数"; can_retry = $false; escalate = $true }
        }
        default {
            if ($exceeded) {
                return @{ action = "need_human"; reason = "未知失败类型 '$FailureType' 且已超重试上限"; can_retry = $false; escalate = $true }
            }
            return @{ action = "retry"; reason = "未知失败类型，尝试重试"; can_retry = $true; escalate = $false }
        }
    }
}

function Test-FileChanges {
    <#
    .SYNOPSIS 检测指定目录在某时间点后是否有文件变化
    #>
    param(
        [Parameter(Mandatory)][string]$ProjectRoot,
        [Parameter(Mandatory)][datetime]$Since,
        [string[]]$ExpectedFiles = @()
    )
    $changed = @()
    if ($ExpectedFiles.Count -gt 0) {
        foreach ($f in $ExpectedFiles) {
            $path = Join-Path $ProjectRoot $f
            if (Test-Path $path) {
                $item = Get-Item $path
                if ($item.LastWriteTime -gt $Since) { $changed += $f }
            }
        }
    } else {
        # 检查 src/ 目录
        $srcDir = Join-Path $ProjectRoot "src"
        if (Test-Path $srcDir) {
            $recentFiles = Get-ChildItem $srcDir -Recurse -File | Where-Object { $_.LastWriteTime -gt $Since }
            $changed = $recentFiles | ForEach-Object { $_.FullName.Replace($ProjectRoot, "").TrimStart("\") }
        }
    }
    return $changed
}

function Classify-AgentOutput {
    <#
    .SYNOPSIS 检测 agent 输出是否有效（非空、非偏离、格式正确）
    #>
    param(
        [string]$Output,
        [string]$ExpectedContentPattern = "",
        [string]$TaskId = ""
    )
    if (-not $Output -or $Output.Trim().Length -lt 10) {
        return "NO_OUTPUT"
    }
    # 检测输出是否与任务相关
    if ($TaskId -and $Output -notmatch [regex]::Escape($TaskId) -and $Output.Length -gt 500) {
        # 可能偏离，但不做硬判定（有些有效输出不一定包含 taskId）
    }
    return $null  # 无问题
}

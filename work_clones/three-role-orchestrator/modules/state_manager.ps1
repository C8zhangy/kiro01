#Requires -Version 5.1
<#
.SYNOPSIS
    统一任务状态管理器 — status.json 读写 + 状态机校验
.DESCRIPTION
    替代原有 status.md 的纯文本状态管理，提供机器可读的 JSON 状态。
    向后兼容：同时写 status.md（供人阅读）和 status.json（供编排器判断）。
#>

# 合法状态列表
$script:ValidStates = @(
    "PENDING", "PLANNING", "PLAN_READY",
    "CODING", "CODE_DONE",
    "REVIEWING", "REVIEW_PASSED", "REVIEW_REJECTED",
    "FIXING",
    "TESTING", "TEST_FAILED",
    "DONE",
    "BLOCKED", "FAILED", "NEED_HUMAN"
)

# 状态转移规则：state → 可转移目标列表
$script:StateTransitions = @{
    "PENDING"         = @("PLANNING")
    "PLANNING"        = @("PLAN_READY", "FAILED", "NEED_HUMAN")
    "PLAN_READY"      = @("CODING")
    "CODING"          = @("CODE_DONE", "FAILED", "NEED_HUMAN", "BLOCKED")
    "CODE_DONE"       = @("TESTING", "REVIEWING")
    "REVIEWING"       = @("REVIEW_PASSED", "REVIEW_REJECTED", "FAILED", "NEED_HUMAN")
    "REVIEW_PASSED"   = @("DONE")
    "REVIEW_REJECTED" = @("FIXING", "NEED_HUMAN", "FAILED")
    "FIXING"          = @("CODE_DONE", "FAILED", "NEED_HUMAN")
    "TESTING"         = @("REVIEWING", "TEST_FAILED", "FAILED")
    "TEST_FAILED"     = @("FIXING", "NEED_HUMAN", "FAILED")
    "DONE"            = @()
    "BLOCKED"         = @("PENDING", "CODING", "NEED_HUMAN")
    "FAILED"          = @("PENDING", "NEED_HUMAN")
    "NEED_HUMAN"      = @("PENDING", "PLANNING", "CODING", "FIXING")
}

# 新旧状态映射（兼容旧 status.md）
$script:LegacyStateMap = @{
    "planning"              = "PLANNING"
    "executing"             = "CODING"
    "auditing"              = "REVIEWING"
    "done"                  = "DONE"
    "rejected_to_executor"  = "REVIEW_REJECTED"
    "escalated"             = "NEED_HUMAN"
}

function New-TaskStatus {
    <#
    .SYNOPSIS 创建新的 status.json
    #>
    param(
        [Parameter(Mandatory)][string]$TaskDir,
        [Parameter(Mandatory)][string]$TaskId,
        [string]$State = "PENDING",
        [string]$Agent = "",
        [string]$Step = "",
        [int]$MaxRetries = 3
    )
    $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $status = [ordered]@{
        task_id              = $TaskId
        state                = $State
        current_agent        = $Agent
        current_step         = $Step
        retry_count          = 0
        max_retries          = $MaxRetries
        started_at           = $now
        updated_at           = $now
        last_output_at       = $null
        last_file_change_at  = $null
        failure_type         = $null
        failure_reason       = $null
        next_action          = $null
        history              = @(@{ time = $now; from = $null; to = $State; agent = $Agent; reason = "init" })
    }
    $path = Join-Path $TaskDir "status.json"
    $status | ConvertTo-Json -Depth 5 | Set-Content -Path $path -Encoding utf8NoBOM
    # 兼容写 status.md
    Write-LegacyStatus -TaskDir $TaskDir -Status $status
    return $status
}

function Get-TaskStatus {
    <#
    .SYNOPSIS 读取 status.json，如不存在则尝试从 status.md 迁移
    #>
    param([Parameter(Mandatory)][string]$TaskDir)
    $jsonPath = Join-Path $TaskDir "status.json"
    if (Test-Path $jsonPath) {
        return Get-Content $jsonPath -Raw -Encoding utf8 | ConvertFrom-Json
    }
    # 向后兼容：从 status.md 迁移
    $mdPath = Join-Path $TaskDir "status.md"
    if (Test-Path $mdPath) {
        $content = Get-Content $mdPath -Raw -Encoding utf8
        $state = "PENDING"
        $rejectCount = 0
        if ($content -match "状态：(\S+)") {
            $legacyState = $Matches[1]
            if ($script:LegacyStateMap.ContainsKey($legacyState)) {
                $state = $script:LegacyStateMap[$legacyState]
            }
        }
        if ($content -match "REJECT 累计：(\d+)") { $rejectCount = [int]$Matches[1] }
        $taskId = Split-Path $TaskDir -Leaf
        $status = New-TaskStatus -TaskDir $TaskDir -TaskId $taskId -State $state
        $status.retry_count = $rejectCount
        Save-TaskStatus -TaskDir $TaskDir -Status $status
        return $status
    }
    return $null
}

function Set-TaskState {
    <#
    .SYNOPSIS 状态转移（带校验）
    #>
    param(
        [Parameter(Mandatory)][string]$TaskDir,
        [Parameter(Mandatory)][string]$NewState,
        [string]$Agent = "",
        [string]$Reason = "",
        [string]$FailureType = $null,
        [string]$FailureReason = $null,
        [string]$NextAction = $null
    )
    $status = Get-TaskStatus -TaskDir $TaskDir
    if (-not $status) {
        Write-Warning "status.json not found in $TaskDir"
        return $null
    }
    $oldState = $status.state
    # 校验状态转移合法性
    if ($script:StateTransitions.ContainsKey($oldState)) {
        $allowed = $script:StateTransitions[$oldState]
        if ($allowed.Count -gt 0 -and $NewState -notin $allowed) {
            Write-Warning "非法状态转移: $oldState → $NewState (允许: $($allowed -join ', '))"
            # 不阻止，但记录警告
        }
    }
    $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $status.state = $NewState
    $status.updated_at = $now
    if ($Agent) { $status.current_agent = $Agent }
    if ($FailureType) { $status.failure_type = $FailureType }
    if ($FailureReason) { $status.failure_reason = $FailureReason }
    if ($NextAction) { $status.next_action = $NextAction }
    # 追加历史
    $entry = @{ time = $now; from = $oldState; to = $NewState; agent = $Agent; reason = $Reason }
    $history = @($status.history) + @($entry)
    $status.history = $history
    Save-TaskStatus -TaskDir $TaskDir -Status $status
    return $status
}

function Update-TaskTimestamp {
    <#
    .SYNOPSIS 更新输出/文件变化时间戳
    #>
    param(
        [Parameter(Mandatory)][string]$TaskDir,
        [switch]$Output,
        [switch]$FileChange
    )
    $status = Get-TaskStatus -TaskDir $TaskDir
    if (-not $status) { return }
    $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    if ($Output) { $status.last_output_at = $now }
    if ($FileChange) { $status.last_file_change_at = $now }
    $status.updated_at = $now
    Save-TaskStatus -TaskDir $TaskDir -Status $status
}

function Increment-RetryCount {
    param([Parameter(Mandatory)][string]$TaskDir)
    $status = Get-TaskStatus -TaskDir $TaskDir
    if (-not $status) { return 0 }
    $status.retry_count = $status.retry_count + 1
    $status.updated_at = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Save-TaskStatus -TaskDir $TaskDir -Status $status
    return $status.retry_count
}

function Test-MaxRetries {
    param([Parameter(Mandatory)][string]$TaskDir)
    $status = Get-TaskStatus -TaskDir $TaskDir
    if (-not $status) { return $false }
    return ($status.retry_count -ge $status.max_retries)
}

# --- 内部函数 ---

function Save-TaskStatus {
    param([string]$TaskDir, $Status)
    $path = Join-Path $TaskDir "status.json"
    $Status | ConvertTo-Json -Depth 5 | Set-Content -Path $path -Encoding utf8NoBOM
    Write-LegacyStatus -TaskDir $TaskDir -Status $Status
}

function Write-LegacyStatus {
    param([string]$TaskDir, $Status)
    # 反向映射供人阅读
    $reverseMap = @{}
    foreach ($k in $script:LegacyStateMap.Keys) { $reverseMap[$script:LegacyStateMap[$k]] = $k }
    $legacyState = if ($reverseMap.ContainsKey($Status.state)) { $reverseMap[$Status.state] } else { $Status.state.ToLower() }
    $content = @"
状态：$legacyState
更新：$($Status.updated_at)
当前角色：$($Status.current_agent)
窗口标识：orchestrator
REJECT 累计：$($Status.retry_count)
state_json：$($Status.state)
failure_type：$($Status.failure_type)
next_action：$($Status.next_action)
"@
    Set-Content -Path (Join-Path $TaskDir "status.md") -Value $content -Encoding utf8NoBOM
}

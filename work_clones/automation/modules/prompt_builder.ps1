#Requires -Version 5.1
<#
.SYNOPSIS
    Prompt 构建器 — 根据失败类型自动生成修复/约束 prompt
#>

function Build-FixPrompt {
    param(
        [Parameter(Mandatory)][string]$TaskDir,
        [Parameter(Mandatory)][string]$TaskId,
        [string]$ProjectRoot = ""
    )
    if (-not $ProjectRoot) { $ProjectRoot = Split-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) }
    $taskCardPath = Join-Path $TaskDir "task-card.md"
    $auditPath = Join-Path $TaskDir "audit.md"
    $selfCheckPath = Join-Path $TaskDir "self-check.md"

    $taskCardEssential = "(无)"
    if (Test-Path $taskCardPath) {
        $tcContent = Get-Content $taskCardPath -Raw -Encoding utf8
        $sections = @()
        foreach ($sec in @(3, 5)) {
            $pattern = "(?ms)(## ${sec}[\.\s、．].*?)(?=## \d|\z)"
            if ($tcContent -match $pattern) { $sections += $Matches[1].Trim() }
        }
        $taskCardEssential = if ($sections.Count -gt 0) { $sections -join "`n`n" } else { $tcContent }
    }

    $auditEssential = "(无)"
    if (Test-Path $auditPath) {
        $auContent = Get-Content $auditPath -Raw -Encoding utf8
        $auSections = @()
        foreach ($sec in @(7, 9)) {
            $pattern = "(?ms)(## ${sec}[\.\s、．].*?)(?=## \d|\z)"
            if ($auContent -match $pattern) { $auSections += $Matches[1].Trim() }
        }
        $auditEssential = if ($auSections.Count -gt 0) { $auSections -join "`n`n" } else { $auContent }
    }

    $selfCheckFiles = "(无)"
    if (Test-Path $selfCheckPath) {
        $scContent = Get-Content $selfCheckPath -Raw -Encoding utf8
        $pattern = "(?ms)(## 1[\.\s、．].*?)(?=## \d|\z)"
        if ($scContent -match $pattern) { $selfCheckFiles = $Matches[1].Trim() }
        else { $selfCheckFiles = $scContent }
    }

    $prompt = @"
【修复任务】$TaskId

你是执行者。审计员拒绝了你的产出，请按以下要求修复。

## 修复规则
- 只修复审计指出的问题，不扩大范围
- 修复后必须重新运行测试
- 修复后更新 self-check.md
- 文件 ≤ 300 行 | 函数 ≤ 50 行

## 接口契约与验收标准（目标参考）
$taskCardEssential

## 审计问题清单与修复建议（必须全部修复）
$auditEssential

## 当前文件清单
$selfCheckFiles

## 工作目录
$ProjectRoot

## 虚拟环境
$ProjectRoot\.venv

## 完成标准
1. 审计中所有阻塞性问题(B-*)全部修复
2. 一般性问题(G-*)尽量修复
3. 测试全绿
4. 更新 self-check.md
"@
    $fixPromptPath = Join-Path $TaskDir "fix_prompt.md"
    Set-Content -Path $fixPromptPath -Value $prompt -Encoding utf8NoBOM
    return $fixPromptPath
}

function Build-TestFixPrompt {
    param(
        [Parameter(Mandatory)][string]$TaskDir,
        [Parameter(Mandatory)][string]$TaskId,
        [string]$TestLog = "",
        [string]$ProjectRoot = ""
    )
    if (-not $ProjectRoot) { $ProjectRoot = Split-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) }
    $taskCardPath = Join-Path $TaskDir "task-card.md"

    $taskCardInterface = "(无)"
    if (Test-Path $taskCardPath) {
        $tcContent = Get-Content $taskCardPath -Raw -Encoding utf8
        $pattern = "(?ms)(## 3[\.\s、．].*?)(?=## \d|\z)"
        if ($tcContent -match $pattern) { $taskCardInterface = $Matches[1].Trim() }
        else { $taskCardInterface = $tcContent }
    }

    if (-not $TestLog) {
        $testLogPath = Join-Path $TaskDir "test_log.txt"
        if (Test-Path $testLogPath) {
            $lines = Get-Content $testLogPath -Encoding utf8
            if ($lines.Count -gt 80) { $TestLog = ($lines | Select-Object -Last 80) -join "`n" }
            else { $TestLog = $lines -join "`n" }
        }
    }

    $prompt = @"
【测试修复】$TaskId

测试失败了。请根据测试日志修复代码。

## 规则
- 只修复导致测试失败的问题
- 不改变接口设计
- 修复后重新运行全部测试确认通过

## 接口契约（参考）
$taskCardInterface

## 测试失败日志
``````
$TestLog
``````

## 工作目录
$ProjectRoot

## 虚拟环境
$ProjectRoot\.venv

## 完成标准
1. 所有失败的测试修复为 PASS
2. 不引入新的测试失败
3. 更新 self-check.md
"@
    $fixPromptPath = Join-Path $TaskDir "fix_prompt.md"
    Set-Content -Path $fixPromptPath -Value $prompt -Encoding utf8NoBOM
    return $fixPromptPath
}

function Build-ConstrainedPrompt {
    param(
        [Parameter(Mandatory)][string]$OriginalPrompt,
        [string]$FailureType = "",
        [string[]]$ExpectedFiles = @()
    )
    $constraint = switch ($FailureType) {
        "NO_OUTPUT" {
            @"

【强制约束 — 上次执行无输出】
- 你必须产出内容。即使遇到问题也要输出错误描述。
- 每处理完一个文件就输出进度。
- 完成后必须写入 self-check.md。
"@
        }
        "NO_FILE_CHANGE" {
            $fileList = if ($ExpectedFiles.Count -gt 0) { ($ExpectedFiles -join "`n- ") } else { "按 task-card 中的文件列表" }
            @"

【强制约束 — 上次执行无文件变化】
- 你上次运行后没有修改任何文件。这是不允许的。
- 你必须修改以下文件：
- $fileList
- 如果无法完成，请明确说明原因。
"@
        }
        "TIMEOUT" {
            @"

【强制约束 — 上次执行超时】
- 请缩小处理范围，优先完成核心功能。
- 不要尝试一次完成所有内容。
- 每步完成后立即写入文件。
"@
        }
        default { "" }
    }
    return $OriginalPrompt + $constraint
}

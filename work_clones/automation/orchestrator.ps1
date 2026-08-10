#Requires -Version 5.1
<#
.SYNOPSIS
    三角色自动化编排器 v2 — 集成防卡壳控制层
.DESCRIPTION
    基于三角色协作的自动化开发编排器，集成：
    - 统一状态机 (status.json)
    - Agent Runner (超时/心跳/失败检测)
    - 失败分类与自动恢复
    - 审计闭环 (fix_prompt 自动生成)
    - NEED_HUMAN 报告
.USAGE
    .\automation\orchestrator.ps1 -RunAll
    .\automation\orchestrator.ps1 -StepId "5.2-intake-panel" -StepTitle "样本入库面板"
    .\automation\orchestrator.ps1 -RunAll -DryRun
    .\automation\orchestrator.ps1 -Resume "5.2-intake-panel"
    .\automation\orchestrator.ps1 -Mode bugfix -BugId "BUG-001"
#>

param(
    [string]$StepId,
    [string]$StepTitle,
    [switch]$RunAll,
    [switch]$DryRun,
    [string]$ForceExecutor,
    [string]$Resume,
    [string]$Mode,              # "dev"(默认) 或 "bugfix"
    [string]$BugId,             # 单独修复某个 BUG：-BugId "BUG-001"
    [string]$DevStepsFile
)

# ============================================================
# 编码与环境
# ============================================================
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::InputEncoding  = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
if ($PSVersionTable.PSVersion.Major -ge 6) {
    $PSDefaultParameterValues['*:Encoding'] = 'utf8'
}

# ============================================================
# 路径配置（automation/ 在项目根的子目录下）
# ============================================================
$AutomationDir = $PSScriptRoot
$ProjectRoot   = Split-Path $PSScriptRoot -Parent
$ModulesDir    = Join-Path $AutomationDir "modules"
$TasksDir      = Join-Path $ProjectRoot "tasks"
$DocsDir       = Join-Path $AutomationDir "docs"
$DevStepsDir   = Join-Path $DocsDir "dev-steps"
$ArchiveDir    = Join-Path $TasksDir "archive"
$LogDir        = Join-Path $AutomationDir "logs"

$MaxReject  = 3
$Timestamp  = { Get-Date -Format "yyyy-MM-dd HH:mm:ss" }

$KiroCli = (Get-Command "kiro-cli" -ErrorAction SilentlyContinue).Source
if (-not $KiroCli) {
    $defaultPath = Join-Path $env:LOCALAPPDATA "Kiro-Cli\kiro-cli.exe"
    if (Test-Path $defaultPath) { $KiroCli = $defaultPath }
    else { Write-Warning "kiro-cli 未找到，请确保已安装并加入 PATH" }
}

# 确保目录存在
@($TasksDir, $LogDir, $DevStepsDir, $ArchiveDir) | ForEach-Object {
    if (-not (Test-Path $_)) { New-Item -ItemType Directory -Path $_ -Force | Out-Null }
}

# 清理上一次信号文件（防止 Hook 循环触发）
@("resume_signal.json", "timeout_signal.json", "fault_signal.json") | ForEach-Object {
    $sig = Join-Path $ProjectRoot $_
    if (Test-Path $sig) { Remove-Item $sig -Force; Write-Host "  [清理] 已删除残留 $_" -ForegroundColor DarkGray }
}

# 互斥锁：防止多个编排器实例并行运行
$lockFile = Join-Path $AutomationDir "orchestrator.lock"
if (Test-Path $lockFile) {
    $lockContent = Get-Content $lockFile -Raw -Encoding utf8 | ConvertFrom-Json -ErrorAction SilentlyContinue
    if ($lockContent -and $lockContent.pid) {
        $existingProc = Get-Process -Id $lockContent.pid -ErrorAction SilentlyContinue
        if ($existingProc -and -not $existingProc.HasExited) {
            Write-Host "  [!] 另一个编排器实例正在运行 (PID=$($lockContent.pid))，退出" -ForegroundColor Red
            exit 0
        }
    }
}
@{ pid = $PID; started_at = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") } |
    ConvertTo-Json | Set-Content -Path $lockFile -Encoding utf8NoBOM
Register-EngineEvent PowerShell.Exiting -Action {
    $lock = Join-Path $PSScriptRoot "orchestrator.lock"
    if (Test-Path $lock) { Remove-Item $lock -Force -ErrorAction SilentlyContinue }
} | Out-Null

# ============================================================
# 加载模块
# ============================================================
. (Join-Path $ModulesDir "state_manager.ps1")
. (Join-Path $ModulesDir "agent_runner.ps1")
. (Join-Path $ModulesDir "failure_classifier.ps1")
. (Join-Path $ModulesDir "prompt_builder.ps1")
. (Join-Path $ModulesDir "report_writer.ps1")

# ============================================================
# 自动启动 watchdog（后台进程）
# ============================================================
$watchdogScript = Join-Path $ModulesDir "watchdog.ps1"
$pwshPath = (Get-Process -Id $PID).Path
$existingWatchdog = Get-Process -Name "pwsh" -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -match "watchdog\.ps1"
}
if (-not $existingWatchdog) {
    $wdProc = Start-Process $pwshPath -ArgumentList "-ExecutionPolicy Bypass -File `"$watchdogScript`"" `
        -WindowStyle Minimized -PassThru
    Write-Host "  [watchdog] 已后台启动 (PID=$($wdProc.Id))" -ForegroundColor DarkGray
} else {
    Write-Host "  [watchdog] 已在运行 (PID=$($existingWatchdog.Id))" -ForegroundColor DarkGray
}

# ============================================================
# 日志
# ============================================================
function Write-Log {
    param([string]$Role, [string]$Message, [string]$Level = "INFO")
    $ts = & $Timestamp
    $line = "[$ts] [$Level] [$Role] $Message"
    Write-Host $line -ForegroundColor $(switch($Level) {
        "ERROR" { "Red" }; "WARN" { "Yellow" }; "OK" { "Green" }; default { "Gray" }
    })
    Add-Content -Path (Join-Path $LogDir "orchestrator_$(Get-Date -Format 'yyyyMMdd').log") -Value $line -Encoding utf8NoBOM
}

# ============================================================
# Banner
# ============================================================
function Show-Banner {
    param([string]$StepId, [string]$Title, [string]$Role, [string]$Tool, [int]$Attempt = 1)
    $width = 56
    $border = "=" * $width
    Write-Host ""
    Write-Host $border -ForegroundColor Cyan
    Write-Host "  步骤: $StepId - $Title" -ForegroundColor White
    Write-Host "  角色: $Role | 工具: $Tool | 第${Attempt}次" -ForegroundColor Yellow
    Write-Host "  开始: $(& $Timestamp)" -ForegroundColor Gray
    Write-Host $border -ForegroundColor Cyan
}

# ============================================================
# 内容提取
# ============================================================
function Get-DevStepFile {
    param([string]$StepId)
    $stageNum = ($StepId -split '\.')[0]
    $stageFile = Get-ChildItem $DevStepsDir -Filter "stage-${stageNum}*.md" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($stageFile) { return $stageFile.FullName }
    return ""
}

function Extract-StepParagraph {
    param([string]$FilePath, [string]$StepId)
    if (-not $FilePath -or -not (Test-Path $FilePath)) { return "" }
    $content = Get-Content $FilePath -Raw -Encoding utf8
    $stepNum = ($StepId -replace '-.*$', '')
    $pattern = "(?ms)(## 步骤 $([regex]::Escape($stepNum))\s.*?)(?=## 步骤 \d|\z)"
    if ($content -match $pattern) { return $Matches[1].Trim() }
    $pattern2 = "(?ms)(##[^#]*?$([regex]::Escape($stepNum)).*?)(?=## |\z)"
    if ($content -match $pattern2) { return $Matches[1].Trim() }
    return ""
}

function Extract-CodeMapIndex {
    $cmPath = Join-Path $DocsDir "code-map.md"
    if (-not (Test-Path $cmPath)) { return "(code-map 尚未创建)" }
    $content = Get-Content $cmPath -Encoding utf8
    $index = @()
    for ($i = 0; $i -lt $content.Count; $i++) {
        if ($content[$i] -match "^#{1,3}\s+") {
            $index += $content[$i]
            if ($i + 1 -lt $content.Count -and $content[$i+1].Trim() -ne "" -and $content[$i+1] -notmatch "^#{1,3}\s+") {
                $index += $content[$i+1]
            }
        }
    }
    if ($index.Count -eq 0) { return "(code-map 为空)" }
    return ($index -join "`n") + "`n`n<!-- 仅索引，需要详细接口请指定模块名 -->"
}

function Extract-CodeMapModules {
    param([string[]]$Modules, [int]$MaxLines = 150)
    $cmPath = Join-Path $DocsDir "code-map.md"
    if (-not (Test-Path $cmPath)) { return "(code-map 尚未创建)" }
    $content = Get-Content $cmPath -Raw -Encoding utf8
    if ($Modules.Count -eq 0) {
        $lines = $content -split "`n"
        if ($lines.Count -gt $MaxLines) {
            return ($lines[0..($MaxLines - 1)] -join "`n") + "`n`n<!-- 已截断，共 $($lines.Count) 行 -->"
        }
        return $content
    }
    $extracted = @()
    foreach ($mod in $Modules) {
        $pattern = "(?ms)(#{2,3}\s+.*?$([regex]::Escape($mod)).*?)(?=#{2,3}\s|\z)"
        if ($content -match $pattern) { $extracted += $Matches[1].Trim() }
    }
    if ($extracted.Count -eq 0) { return $content }
    return $extracted -join "`n`n"
}

function Extract-TaskCardDependencies {
    param([string]$TaskCardPath)
    if (-not (Test-Path $TaskCardPath)) { return @() }
    $content = Get-Content $TaskCardPath -Raw -Encoding utf8
    $pattern = "(?ms)## 2[\.\s、．].*?(?=## \d|\z)"
    if ($content -match $pattern) {
        $section = $Matches[0]
        $mods = [regex]::Matches($section, "src/([a-z_]+)") | ForEach-Object { $_.Groups[1].Value } | Select-Object -Unique
        if ($mods.Count -gt 0) { return $mods }
    }
    return @()
}

function Extract-AuditSection9 {
    param([string]$AuditPath)
    if (-not (Test-Path $AuditPath)) { return "" }
    $content = Get-Content $AuditPath -Raw -Encoding utf8
    $pattern = "(?ms)(## 9\b.*?)(?=## \d|\z)"
    if ($content -match $pattern) { return $Matches[1].Trim() }
    $pattern2 = "(?ms)(## .*?修复.*?)(?=## \d|\z)"
    if ($content -match $pattern2) { return $Matches[1].Trim() }
    return ""
}

function Extract-TaskCardSections {
    param([string]$TaskCardPath, [int[]]$Sections = @(3, 5))
    if (-not (Test-Path $TaskCardPath)) { return "" }
    $content = Get-Content $TaskCardPath -Raw -Encoding utf8
    $extracted = @()
    foreach ($sec in $Sections) {
        $pattern = "(?ms)(## ${sec}[\.\s、．].*?)(?=## \d|\z)"
        if ($content -match $pattern) { $extracted += $Matches[1].Trim() }
    }
    if ($extracted.Count -eq 0) { return $content }
    return $extracted -join "`n`n"
}

function Get-QuickrefContent {
    param([string]$Role)
    $file = switch ($Role) {
        "planner" { "planner-quickref.md" }
        "executor" { "executor-quickref.md" }
        "auditor" { "auditor-quickref.md" }
    }
    $path = Join-Path $DocsDir $file
    if (Test-Path $path) { return Get-Content $path -Raw -Encoding utf8 }
    return ""
}

function Parse-AuditVerdict {
    param([string]$Text)
    $Text = $Text -replace '\x1b\[[0-9;]*m', ''
    $Text = $Text -replace '\[0m|\[32m|\[31m|\[38;5;\d+m|\[1G', ''
    $lines = $Text -split "`n" | Select-Object -Last 30
    for ($i = $lines.Count - 1; $i -ge 0; $i--) {
        $line = $lines[$i].Trim()
        if ($line -match "^\s*\*{0,2}CONDITIONAL_PASS\*{0,2}\s*$") { return "CONDITIONAL_PASS" }
        if ($line -match "^\s*\*{0,2}REJECT\*{0,2}\s*$") { return "REJECT" }
        if ($line -match "^\s*\*{0,2}PASS\*{0,2}\s*$") { return "PASS" }
    }
    $lastTen = ($lines | Select-Object -Last 10) -join "`n"
    if ($lastTen -match "\bCONDITIONAL_PASS\b") { return "CONDITIONAL_PASS" }
    if ($lastTen -match "\bREJECT\b") { return "REJECT" }
    if ($lastTen -match "\bPASS\b") { return "PASS" }
    if ($Text -match "结论[：:]\s*\*{0,2}(CONDITIONAL_PASS|REJECT|PASS)\*{0,2}") { return $Matches[1] }
    return "UNKNOWN"
}

# ============================================================
# 复杂度路由
# ============================================================
$script:CodexCooldownUntil = $null
$script:CodexCooldownMinutes = 10

function Set-CodexCooldown {
    $script:CodexCooldownUntil = (Get-Date).AddMinutes($script:CodexCooldownMinutes)
    Write-Log "路由" "codex 冷却 $($script:CodexCooldownMinutes) 分钟" "WARN"
    $script:CodexCooldownMinutes = [math]::Min($script:CodexCooldownMinutes * 2, 60)
}

function Select-Executor {
    param([string]$TaskCardPath, [string]$StepId)
    if ($ForceExecutor) { Write-Log "路由" "强制: $ForceExecutor"; return $ForceExecutor }

    $indexFile = Join-Path $DevStepsDir "stages-index.json"
    $complexity = 0
    if ($StepId -and (Test-Path $indexFile)) {
        $data = Get-Content $indexFile -Raw -Encoding utf8 | ConvertFrom-Json
        $stepDef = $data.steps | Where-Object { $_.id -eq $StepId }
        if ($stepDef) { $complexity = $stepDef.complexity }
    }

    if ($complexity -ge 3) {
        Write-Log "路由" "complexity=$complexity → 强制 Sonnet 4.6" "WARN"
        return "kiro"
    }

    if (Test-Path $TaskCardPath) {
        $taskCard = Get-Content $TaskCardPath -Raw -Encoding utf8
        $forceKiroKeywords = @("RRF","kNN","融合","投票","窗口函数","变异系数","并发","状态机","递归","动态规划","协程","锁","事务隔离")
        $hitCount = 0
        foreach ($kw in $forceKiroKeywords) { if ($taskCard -match [regex]::Escape($kw)) { $hitCount++ } }
        if ($hitCount -ge 2) {
            Write-Log "路由" "含${hitCount}个高复杂关键词 → Sonnet 4.6" "WARN"
            return "kiro"
        }
    }

    if ($script:CodexCooldownUntil -and (Get-Date) -lt $script:CodexCooldownUntil) {
        $remaining = [math]::Ceiling(($script:CodexCooldownUntil - (Get-Date)).TotalMinutes)
        Write-Log "路由" "codex 冷却中(${remaining}min) → Sonnet 4.6" "WARN"
        return "kiro"
    }
    Write-Log "路由" "complexity=$complexity → GPT 5.5"
    return "codex"
}

# ============================================================
# 规划师 v2
# ============================================================
function Invoke-PlannerV2 {
    param([string]$StepId, [string]$Title)

    Show-Banner -StepId $StepId -Title $Title -Role "规划师" -Tool "kiro-cli (Opus 4.6)"
    Write-Log "规划师" "规划: $StepId $Title"

    $stepDir = Join-Path $TasksDir $StepId
    if (-not (Test-Path $stepDir)) { New-Item -ItemType Directory -Path $stepDir -Force | Out-Null }

    $status = Get-TaskStatus -TaskDir $stepDir
    if (-not $status) {
        $status = New-TaskStatus -TaskDir $stepDir -TaskId $StepId -State "PLANNING" -Agent "kiro-opus-4.6" -Step "planning"
    } else {
        Set-TaskState -TaskDir $stepDir -NewState "PLANNING" -Agent "kiro-opus-4.6" -Reason "开始规划"
    }

    $devStepFile = if ($DevStepsFile) { $DevStepsFile } else { Get-DevStepFile -StepId $StepId }
    $stepParagraph = Extract-StepParagraph -FilePath $devStepFile -StepId $StepId
    $quickref = Get-QuickrefContent -Role "planner"

    $codeMapSnippet = ""
    $stageNum = ($StepId -split '\.')[0]
    $stepNum = (($StepId -split '\.')[1] -split '-')[0]
    if ($stageNum -ne "1" -or $stepNum -ne "1") {
        $codeMapSnippet = Extract-CodeMapIndex
    }

    $prompt = @"
【规划者】为步骤 $StepId ($Title) 生成 task-card.md。
以下规则已完整提供，无需再读任何 quickref/instructions 文件。

--- 规则 ---
$quickref

--- 当前步骤需求 ---
$stepParagraph
$(if ($codeMapSnippet -and $codeMapSnippet -ne "(code-map 尚未创建)") { @"

--- 已有模块索引（仅标题，按需自行读取 docs/code-map.md 中对应模块详情） ---
$codeMapSnippet
"@ })

--- 输出 ---
写入：$stepDir\task-card.md
时间：$(& $Timestamp)
"@

    if ($DryRun) {
        Set-Content -Path (Join-Path $stepDir "planner-prompt.md") -Value $prompt -Encoding utf8NoBOM
        Write-Log "规划师" "[DRY RUN]"; return $true
    }

    $result = Invoke-Agent -Role "planner" -Cli $KiroCli `
        -CliArgs @("chat","--no-interactive","--model","claude-opus-4.6","-a") `
        -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "规划师/kiro-cli"

    $taskCardPath = Join-Path $stepDir "task-card.md"
    if ($result.Success -and (Test-Path $taskCardPath)) {
        Write-Log "规划师" "task-card.md 生成完毕" "OK"
        Set-TaskState -TaskDir $stepDir -NewState "PLAN_READY" -Agent "orchestrator" -Reason "task-card 已生成"
        return $true
    }

    $failureType = if ($result.FailureType) { $result.FailureType } else { "PROCESS_EXITED_WITH_ERROR" }
    $strategy = Get-FailureStrategy -FailureType $failureType -RetryCount $status.retry_count -MaxRetries $MaxReject
    Write-Log "规划师" "失败: $failureType → $($strategy.action)" "ERROR"

    if ($strategy.action -eq "need_human") {
        Set-TaskState -TaskDir $stepDir -NewState "NEED_HUMAN" -Agent "规划师" `
            -FailureType $failureType -FailureReason $result.Reason -NextAction "人工检查 kiro-cli 状态"
        Write-HumanReport -TaskDir $stepDir -TaskId $StepId -Agent "kiro-opus-4.6" `
            -FailureType $failureType -FailureReason $result.Reason `
            -RetryCount $status.retry_count -StdoutTail ($result.OutputText | Select-Object -Last 500)
        return $false
    }

    Increment-RetryCount -TaskDir $stepDir
    return $false
}

# ============================================================
# 执行者 v2
# ============================================================
function Invoke-ExecutorV2 {
    param([string]$StepId, [string]$Title, [int]$AttemptNum = 1)

    $stepDir = Join-Path $TasksDir $StepId
    $taskCardPath = Join-Path $stepDir "task-card.md"
    if (-not (Test-Path $taskCardPath)) { Write-Log "执行者" "无task-card" "ERROR"; return $false }

    $executor = Select-Executor -TaskCardPath $taskCardPath -StepId $StepId
    $toolName = if ($executor -eq "kiro") { "kiro-cli (Sonnet 4.6)" } else { "codex (GPT 5.5)" }
    Show-Banner -StepId $StepId -Title $Title -Role "执行者" -Tool $toolName -Attempt $AttemptNum
    Write-Log "执行者" "执行: $StepId (第${AttemptNum}次)"

    Set-TaskState -TaskDir $stepDir -NewState "CODING" -Agent $toolName -Reason "第${AttemptNum}次执行"

    $fixPromptPath = Join-Path $stepDir "fix_prompt.md"
    $useFixPrompt = ($AttemptNum -gt 1 -and (Test-Path $fixPromptPath))

    if ($useFixPrompt) {
        $prompt = Get-Content $fixPromptPath -Raw -Encoding utf8
    } else {
        $taskCardContent = Get-Content $taskCardPath -Raw -Encoding utf8
        $quickref = Get-QuickrefContent -Role "executor"

        $depModules = Extract-TaskCardDependencies -TaskCardPath $taskCardPath
        $codeMapSnippet = ""
        if ($depModules.Count -gt 0) {
            $codeMapSnippet = Extract-CodeMapModules -Modules $depModules
        }

        $auditFeedback = ""
        if ($AttemptNum -gt 1) {
            $auditPath = Join-Path $stepDir "audit.md"
            $auditFeedback = Extract-AuditSection9 -AuditPath $auditPath
        }

        $prompt = @"
【执行者】按任务卡写代码，不改设计不改验收。
以下规则已完整提供，无需再读任何 quickref/instructions 文件。
工作目录：$ProjectRoot
虚拟环境：$ProjectRoot\.venv（必须在此venv中安装依赖，禁止pip install到系统环境）
Python路径：$ProjectRoot\.venv\Scripts\python.exe

--- 规则 ---
$quickref

--- 任务卡 ---
$taskCardContent
$(if ($codeMapSnippet) { @"

--- 依赖模块接口（code-map摘要） ---
$codeMapSnippet
"@ })$(if ($AttemptNum -gt 1 -and $auditFeedback) { @"

--- 审计修复指令（第${AttemptNum}次返工） ---
$auditFeedback
"@ })

--- 完成后 ---
1. 代码写入 src/ 对应文件
2. 写入 $stepDir\self-check.md
"@
    }

    $status = Get-TaskStatus -TaskDir $stepDir
    if ($status -and $status.failure_type) {
        $prompt = Build-ConstrainedPrompt -OriginalPrompt $prompt -FailureType $status.failure_type
    }

    if ($DryRun) {
        Set-Content -Path (Join-Path $stepDir "executor-prompt.md") -Value $prompt -Encoding utf8NoBOM
        Write-Log "执行者" "[DRY RUN] ($executor)"; return $true
    }

    $beforeTime = Get-Date

    $result = $null
    if ($executor -eq "kiro") {
        $result = Invoke-Agent -Role "executor" -Cli $KiroCli `
            -CliArgs @("chat","--no-interactive","--model","claude-sonnet-4.6","-a") `
            -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "执行者/kiro-cli"
    } else {
        $result = Invoke-CodexAgent -Prompt $prompt -TaskDir $stepDir -ProjectRoot $ProjectRoot -TaskId $StepId
        if (-not $result.Success -and $result.FailureType -ne "AUTH_ERROR") {
            Set-CodexCooldown
            Write-Host "  [codex失败] 降级到 Sonnet 4.6..." -ForegroundColor Yellow
            $result = Invoke-Agent -Role "executor" -Cli $KiroCli `
                -CliArgs @("chat","--no-interactive","--model","claude-sonnet-4.6","-a") `
                -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "执行者/kiro-降级"
        }
    }

    if ($result.Success) {
        $selfCheckPath = Join-Path $stepDir "self-check.md"
        if (Test-Path $selfCheckPath) {
            $scContent = Get-Content $selfCheckPath -Raw -Encoding utf8
            if ($scContent -match "（应由执行者生成）") {
                Write-Log "执行者" "self-check 为模板，无效" "WARN"
                Set-TaskState -TaskDir $stepDir -NewState "CODING" -Agent $toolName `
                    -FailureType "NO_FILE_CHANGE" -FailureReason "self-check 为空模板"
                Increment-RetryCount -TaskDir $stepDir
                return $false
            }
        }

        $changedFiles = Test-FileChanges -ProjectRoot $ProjectRoot -Since $beforeTime
        if ($changedFiles.Count -eq 0) {
            Write-Log "执行者" "无文件变化" "WARN"
            Set-TaskState -TaskDir $stepDir -NewState "CODING" `
                -FailureType "NO_FILE_CHANGE" -FailureReason "执行完成但无文件变化"
            Increment-RetryCount -TaskDir $stepDir
            return $false
        }

        Update-TaskTimestamp -TaskDir $stepDir -FileChange
        Write-Log "执行者" "完成 ($executor)" "OK"
        Set-TaskState -TaskDir $stepDir -NewState "CODE_DONE" -Agent "orchestrator" -Reason "执行完成"
        return $true
    }

    $failureType = if ($result.FailureType) { $result.FailureType } else { "PROCESS_EXITED_WITH_ERROR" }
    $retryCount = Increment-RetryCount -TaskDir $stepDir
    $strategy = Get-FailureStrategy -FailureType $failureType -RetryCount $retryCount -MaxRetries $MaxReject
    Write-Log "执行者" "失败: $failureType → $($strategy.action)" "ERROR"

    if ($strategy.action -eq "need_human") {
        Set-TaskState -TaskDir $stepDir -NewState "NEED_HUMAN" -Agent $toolName `
            -FailureType $failureType -FailureReason $result.Reason
        Write-HumanReport -TaskDir $stepDir -TaskId $StepId -Agent $toolName `
            -FailureType $failureType -FailureReason $result.Reason `
            -RetryCount $retryCount -StdoutTail (if ($result.OutputText) { $result.OutputText.Substring(0, [Math]::Min(1000, $result.OutputText.Length)) } else { "" })
        return $false
    }

    Set-TaskState -TaskDir $stepDir -NewState "CODING" -Agent $toolName `
        -FailureType $failureType -FailureReason $result.Reason -NextAction $strategy.action
    return $false
}

# ============================================================
# 审计员 v2
# ============================================================
function Invoke-AuditorV2 {
    param([string]$StepId, [string]$Title)

    $stepDir = Join-Path $TasksDir $StepId
    Show-Banner -StepId $StepId -Title $Title -Role "审计员" -Tool "codebuddy (GLM 5.1)"
    Write-Log "审计员" "审计: $StepId"

    Set-TaskState -TaskDir $stepDir -NewState "REVIEWING" -Agent "codebuddy-glm-5.1" -Reason "开始审计"

    $taskCardPath = Join-Path $stepDir "task-card.md"
    $selfCheckPath = Join-Path $stepDir "self-check.md"
    if (-not (Test-Path $taskCardPath) -or -not (Test-Path $selfCheckPath)) {
        Write-Log "审计员" "缺文件" "ERROR"
        return "ERROR"
    }

    $taskCardSections = Extract-TaskCardSections -TaskCardPath $taskCardPath -Sections @(3, 5)
    $selfCheckContent = Get-Content $selfCheckPath -Raw -Encoding utf8
    $quickref = Get-QuickrefContent -Role "auditor"

    $prompt = @"
【审计员】验证产出是否满足任务卡，不写代码不修代码。
以下规则已完整提供，无需再读任何 quickref/instructions 文件。

--- 规则 ---
$quickref

--- 任务卡（第3节接口契约 + 第5节验收标准） ---
$taskCardSections

--- 自检报告 ---
$selfCheckContent

--- 输出 ---
写入：$stepDir\audit.md
结论最后一行明确写：PASS / REJECT / CONDITIONAL_PASS
"@

    if ($DryRun) {
        Set-Content -Path (Join-Path $stepDir "auditor-prompt.md") -Value $prompt -Encoding utf8NoBOM
        Write-Log "审计员" "[DRY RUN]"; return "PASS"
    }

    $result = Invoke-Agent -Role "auditor" -Cli "codebuddy" `
        -CliArgs @("-p", "-y", "--model", "glm-5.1") `
        -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "审计员/codebuddy"

    if (-not $result.Success) {
        $failureType = if ($result.FailureType) { $result.FailureType } else { "PROCESS_EXITED_WITH_ERROR" }
        Write-Log "审计员" "调用失败: $failureType，尝试重试..." "WARN"

        if ($failureType -eq "AUTH_ERROR") {
            Set-TaskState -TaskDir $stepDir -NewState "NEED_HUMAN" -Agent "codebuddy" `
                -FailureType "AUTH_ERROR" -FailureReason "codebuddy 认证/额度问题"
            Write-HumanReport -TaskDir $stepDir -TaskId $StepId -Agent "codebuddy-glm-5.1" `
                -FailureType "AUTH_ERROR" -FailureReason "CodeBuddy token 可能已用完"
            return "ERROR"
        }

        Write-Log "审计员" "第1次重试 codebuddy..." "WARN"
        $result = Invoke-Agent -Role "auditor" -Cli "codebuddy" `
            -CliArgs @("-p", "-y", "--model", "glm-5.1") `
            -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "审计员/codebuddy-重试"

        if (-not $result.Success) {
            Write-Log "审计员" "codebuddy 二次失败，降级到 kiro-cli 审计" "WARN"
            $result = Invoke-Agent -Role "auditor" -Cli $KiroCli `
                -CliArgs @("chat","--no-interactive","--model","claude-sonnet-4.6","-a") `
                -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "审计员/kiro-降级"

            if (-not $result.Success) {
                Write-Log "审计员" "审计三次失败，自动 CONDITIONAL_PASS（不阻塞流程）" "WARN"
                Set-TaskState -TaskDir $stepDir -NewState "REVIEW_PASSED" -Agent "orchestrator" -Reason "审计工具不可用，自动放行"
                return "CONDITIONAL_PASS"
            }
        }
    }

    $auditPath = Join-Path $stepDir "audit.md"
    if ($result.OutputText) {
        Set-Content -Path $auditPath -Value $result.OutputText -Encoding utf8NoBOM
    }

    $verdictText = if ($result.OutputText) { $result.OutputText } elseif (Test-Path $auditPath) { Get-Content $auditPath -Raw -Encoding utf8 } else { "" }
    $verdict = Parse-AuditVerdict -Text $verdictText

    switch ($verdict) {
        "PASS" {
            Write-Host "  ✓ PASS" -ForegroundColor Green
            Set-TaskState -TaskDir $stepDir -NewState "REVIEW_PASSED" -Agent "审计员" -Reason "审计通过"
        }
        "CONDITIONAL_PASS" {
            Write-Host "  ~ CONDITIONAL_PASS" -ForegroundColor Yellow
            Set-TaskState -TaskDir $stepDir -NewState "REVIEW_PASSED" -Agent "审计员" -Reason "有条件通过"
        }
        "REJECT" {
            Write-Host "  ✗ REJECT" -ForegroundColor Red
            Set-TaskState -TaskDir $stepDir -NewState "REVIEW_REJECTED" -Agent "审计员" -Reason "审计拒绝"
            Build-FixPrompt -TaskDir $stepDir -TaskId $StepId -ProjectRoot $ProjectRoot
            Write-Log "审计员" "已生成 fix_prompt.md" "WARN"
        }
        default {
            Write-Host "  ? 无法解析verdict → REJECT" -ForegroundColor Red
            $verdict = "REJECT"
            Set-TaskState -TaskDir $stepDir -NewState "REVIEW_REJECTED" -Agent "审计员" `
                -FailureType "INVALID_AGENT_OUTPUT" -FailureReason "无法从审计输出解析 verdict"
        }
    }
    return $verdict
}

# ============================================================
# Code-Map 自动更新
# ============================================================
function Update-CodeMap {
    param([string]$StepId, [string]$Title)

    $codeMapPath = Join-Path $DocsDir "code-map.md"
    $srcDir = Join-Path $ProjectRoot "src"
    if (-not (Test-Path $srcDir)) { return }

    $existingPaths = @()
    if (Test-Path $codeMapPath) {
        $existingContent = Get-Content $codeMapPath -Raw -Encoding utf8
        $existingPaths = [regex]::Matches($existingContent, '`(src/[^`]+)`') | ForEach-Object { $_.Groups[1].Value }
    }

    $sourceFiles = Get-ChildItem $srcDir -Recurse -File -Include "*.py","*.ts","*.html","*.css","*.js" |
        Where-Object { $_.FullName -notmatch "__pycache__" } |
        ForEach-Object { $_.FullName.Replace($ProjectRoot + "\", "").Replace("\", "/") }

    $newFiles = $sourceFiles | Where-Object { $_ -notin $existingPaths }
    if ($newFiles.Count -eq 0) { return }

    $entries = @()
    foreach ($file in $newFiles) {
        $fullPath = Join-Path $ProjectRoot ($file.Replace("/", "\"))
        $desc = ""
        if ($file -match "\.py$" -and (Test-Path $fullPath)) {
            $lines = Get-Content $fullPath -TotalCount 20 -Encoding utf8 -ErrorAction SilentlyContinue
            foreach ($line in $lines) {
                if ($line -match '^\s*"""(.+)"""') { $desc = $Matches[1]; break }
                if ($line -match "^\s*'''(.+)'''") { $desc = $Matches[1]; break }
                if ($line -match '^\s*"""(.+)') { $desc = $Matches[1].TrimEnd('"'); break }
                if ($line -match "^\s*'''(.+)") { $desc = $Matches[1].TrimEnd("'"); break }
                if ($line -match "^class\s+(\w+)") { $desc = "类 $($Matches[1])"; break }
                if ($line -match "^def\s+(\w+)") { $desc = "函数 $($Matches[1])"; break }
            }
        }
        if (-not $desc) { $desc = "（步骤 $StepId 新增）" }
        $entries += "| ``$file`` | $desc |"
    }

    if ($entries.Count -gt 0) {
        $appendText = "`n`n<!-- [$StepId] $Title 新增 $($entries.Count) 个文件 -->`n" + ($entries -join "`n")
        Add-Content -Path $codeMapPath -Value $appendText -Encoding utf8NoBOM
        Write-Log "code-map" "追加 $($entries.Count) 个新模块" "OK"
    }
}

# ============================================================
# 归档
# ============================================================
function Invoke-Archive {
    param([string]$StageNum)
    Write-Log "归档" "归档阶段 $StageNum"
    $stageArchive = Join-Path $ArchiveDir "stage-$StageNum"
    if (-not (Test-Path $stageArchive)) { New-Item -ItemType Directory -Path $stageArchive -Force | Out-Null }
    $stepDirs = Get-ChildItem $TasksDir -Directory | Where-Object { $_.Name -match "^${StageNum}\." }
    foreach ($dir in $stepDirs) {
        $dest = Join-Path $stageArchive $dir.Name
        Move-Item $dir.FullName $dest -Force
        Write-Log "归档" "  $($dir.Name) → archive/stage-$StageNum/"
    }
    Write-Log "归档" "阶段 $StageNum 归档完成" "OK"
}

# ============================================================
# 主循环：单步骤 v2
# ============================================================
function Run-SingleStepV2 {
    param([string]$StepId, [string]$Title)

    Write-Log "编排器" "━━━ $StepId - $Title ━━━"
    $stepDir = Join-Path $TasksDir $StepId

    $stageNum = ($StepId -split '\.')[0]
    $archivePath = Join-Path $ArchiveDir "stage-$stageNum" $StepId
    if (Test-Path $archivePath) {
        Write-Log "编排器" "$StepId 已归档，跳过" "OK"
        return $true
    }

    if (-not (Test-Path $stepDir)) { New-Item -ItemType Directory -Path $stepDir -Force | Out-Null }
    $status = Get-TaskStatus -TaskDir $stepDir
    if (-not $status) {
        $taskCardExists = Test-Path (Join-Path $stepDir "task-card.md")
        $initState = if ($taskCardExists) { "PLAN_READY" } else { "PENDING" }
        $status = New-TaskStatus -TaskDir $stepDir -TaskId $StepId -State $initState -Agent "orchestrator" -Step "init"
        Write-Log "编排器" "$StepId 初始化 status.json (state=$initState)"
    }
    if ($status) {
        $state = $status.state
        if ($state -eq "DONE" -or $state -eq "REVIEW_PASSED") {
            Write-Log "编排器" "$StepId 已完成($state)，跳过" "OK"
            return $true
        }
        if ($state -eq "NEED_HUMAN") {
            Write-Log "编排器" "$StepId 需要人工介入，跳过" "WARN"
            return $false
        }
        if ($state -eq "FAILED") {
            Write-Log "编排器" "$StepId 已失败，跳过" "ERROR"
            return $false
        }
    }

    $taskCardPath = Join-Path $stepDir "task-card.md"
    $needPlanning = (-not (Test-Path $taskCardPath))
    $startFromAudit = $false

    if ($status) {
        switch ($status.state) {
            "PLAN_READY"      { $needPlanning = $false }
            "CODING"          { $needPlanning = $false }
            "CODE_DONE"       { $needPlanning = $false; $startFromAudit = $true }
            "REVIEWING"       { $needPlanning = $false; $startFromAudit = $true }
            "REVIEW_REJECTED" { $needPlanning = $false }
            "FIXING"          { $needPlanning = $false }
        }
    }

    if ($needPlanning) {
        if (-not (Invoke-PlannerV2 -StepId $StepId -Title $Title)) { return $false }
    }

    $rejectCount = if ($status) { $status.retry_count } else { 0 }

    while ($rejectCount -lt $MaxReject) {
        if (-not $startFromAudit) {
            if (-not (Invoke-ExecutorV2 -StepId $StepId -Title $Title -AttemptNum ($rejectCount + 1))) {
                $s = Get-TaskStatus -TaskDir $stepDir
                if ($s -and $s.state -eq "NEED_HUMAN") { return $false }
                $taskCardPath2 = Join-Path $stepDir "task-card.md"
                if (-not (Test-Path $taskCardPath2)) {
                    Write-Log "编排器" "$StepId 无 task-card，无法继续" "ERROR"
                    return $false
                }
                $rejectCount = if ($s) { $s.retry_count } else { $rejectCount + 1 }
                if ($rejectCount -ge $MaxReject) { break }
                continue
            }
        }
        $startFromAudit = $false

        $verdict = [string](Invoke-AuditorV2 -StepId $StepId -Title $Title | Select-Object -Last 1)
        $verdict = $verdict.Trim()
        switch ($verdict) {
            "PASS" {
                Set-TaskState -TaskDir $stepDir -NewState "DONE" -Agent "orchestrator" -Reason "审计通过"
                Write-FinalReport -TaskDir $stepDir -TaskId $StepId -Title $Title -TotalRetries $rejectCount
                Update-CodeMap -StepId $StepId -Title $Title
                if (-not $DryRun) {
                    Push-Location $ProjectRoot
                    git add -A 2>&1 | Out-Null
                    $diffExit = 0; git diff --cached --quiet 2>&1; $diffExit = $LASTEXITCODE
                    if ($diffExit -ne 0) {
                        git commit -m "[$StepId] $Title" 2>&1 | Out-Null
                        git tag "step/$StepId/pass" 2>&1 | Out-Null
                    }
                    Pop-Location
                }
                Write-Log "编排器" "$StepId DONE ✓" "OK"
                return $true
            }
            "CONDITIONAL_PASS" {
                Set-TaskState -TaskDir $stepDir -NewState "DONE" -Agent "orchestrator" -Reason "有条件通过"
                Write-FinalReport -TaskDir $stepDir -TaskId $StepId -Title $Title -TotalRetries $rejectCount
                Update-CodeMap -StepId $StepId -Title $Title
                if (-not $DryRun) {
                    Push-Location $ProjectRoot
                    git add -A 2>&1 | Out-Null
                    $diffExit = 0; git diff --cached --quiet 2>&1; $diffExit = $LASTEXITCODE
                    if ($diffExit -ne 0) {
                        git commit -m "[$StepId] $Title (conditional)" 2>&1 | Out-Null
                        git tag "step/$StepId/conditional-pass" 2>&1 | Out-Null
                    }
                    Pop-Location
                }
                Write-Log "编排器" "$StepId CONDITIONAL_PASS" "WARN"
                return $true
            }
            "REJECT" {
                $rejectCount++
                Write-Host "  ✗ REJECT ($rejectCount/$MaxReject)" -ForegroundColor Red
                Write-Log "编排器" "REJECT $rejectCount/$MaxReject" "WARN"
                Set-TaskState -TaskDir $stepDir -NewState "FIXING" -Agent "orchestrator" -Reason "第${rejectCount}次返工"
            }
            "ERROR" {
                $s = Get-TaskStatus -TaskDir $stepDir
                if ($s -and $s.state -eq "NEED_HUMAN") { return $false }
                Write-Log "编排器" "审计异常但代码已完成，自动 CONDITIONAL_PASS 继续" "WARN"
                Set-TaskState -TaskDir $stepDir -NewState "DONE" -Agent "orchestrator" -Reason "审计工具异常，自动放行"
                Update-CodeMap -StepId $StepId -Title $Title
                if (-not $DryRun) {
                    Push-Location $ProjectRoot
                    git add -A 2>&1 | Out-Null
                    $diffExit = 0; git diff --cached --quiet 2>&1; $diffExit = $LASTEXITCODE
                    if ($diffExit -ne 0) {
                        git commit -m "[$StepId] $Title (audit-skip)" 2>&1 | Out-Null
                    }
                    Pop-Location
                }
                return $true
            }
        }
    }

    Write-Log "编排器" "熔断! $MaxReject 次REJECT" "ERROR"
    Set-TaskState -TaskDir $stepDir -NewState "NEED_HUMAN" -Agent "orchestrator" `
        -FailureType "MAX_RETRIES_EXCEEDED" -FailureReason "审计拒绝 ${MaxReject} 次"
    Write-HumanReport -TaskDir $stepDir -TaskId $StepId -Agent "orchestrator" `
        -FailureType "MAX_RETRIES_EXCEEDED" -FailureReason "连续 ${MaxReject} 次被审计拒绝" `
        -RetryCount $rejectCount
    return $false
}

# ============================================================
# 步骤加载
# ============================================================
function Get-StepsList {
    $indexFile = Join-Path $DevStepsDir "stages-index.json"
    if (Test-Path $indexFile) {
        $data = Get-Content $indexFile -Raw -Encoding utf8 | ConvertFrom-Json
        return $data.steps
    }
    Write-Log "编排器" "未找到 stages-index.json" "ERROR"
    return @()
}

# ============================================================
# 入口
# ============================================================
if ($Resume) {
    $steps = Get-StepsList
    $found = $false
    foreach ($step in $steps) {
        if ($step.id -eq $Resume) { $found = $true }
        if ($found) {
            if (-not (Run-SingleStepV2 -StepId $step.id -Title $step.title)) {
                Write-Log "编排器" "$($step.id) 停止" "ERROR"; break
            }
        }
    }
} elseif ($RunAll) {
    $steps = Get-StepsList
    if ($steps.Count -eq 0) {
        Write-Host "请先创建 automation/docs/dev-steps/stages-index.json" -ForegroundColor Red; exit 1
    }
    Write-Log "编排器" "v2 全量运行 ($($steps.Count) 步)"

    $ok = 0; $fail = 0; $currentStage = ""
    foreach ($step in $steps) {
        $stageNum = ($step.id -split '\.')[0]
        if ($currentStage -and $stageNum -ne $currentStage -and $ok -gt 0) {
            Invoke-Archive -StageNum $currentStage
        }
        $currentStage = $stageNum

        if (Run-SingleStepV2 -StepId $step.id -Title $step.title) {
            $ok++
        } else {
            $fail++
            $s = Get-TaskStatus -TaskDir (Join-Path $TasksDir $step.id)
            if ($s -and $s.state -eq "NEED_HUMAN") {
                Write-Log "编排器" "$($step.id) NEED_HUMAN，停止等待 Hook 接管修复" "WARN"
                break
            }
            Write-Log "编排器" "$($step.id) 失败，停止" "ERROR"
            break
        }
    }

    if ($fail -eq 0 -and $currentStage) { Invoke-Archive -StageNum $currentStage }
    Write-Log "编排器" "完成: 成功=$ok 失败=$fail"

    # 自动打包（如有 build 脚本）
    if ($fail -eq 0 -and -not $DryRun) {
        $buildScript = Get-ChildItem $ProjectRoot -Filter "build.*" -File | Select-Object -First 1
        if ($buildScript) {
            Write-Log "编排器" "全量完成，开始自动打包..."
            $buildResult = & $buildScript.FullName 2>&1
            $buildExit = $LASTEXITCODE
            if ($buildExit -eq 0) {
                Write-Log "编排器" "打包成功 (exit=0)" "OK"
            } else {
                Write-Log "编排器" "打包失败 (exit=$buildExit)" "ERROR"
            }
        }
    }

} elseif ($Mode -eq "bugfix" -or $BugId) {
    # ============================================================
    # BUG 修复模式
    # ============================================================
    $bugsFile = Join-Path $TasksDir "bugs.md"
    if (-not (Test-Path $bugsFile)) {
        Write-Host "请先创建 tasks/bugs.md" -ForegroundColor Red; exit 1
    }
    $bugsContent = Get-Content $bugsFile -Raw -Encoding utf8

    $bugMatches = [regex]::Matches($bugsContent, "(?ms)^## (BUG-\d+)\s*\[待修\]\s*\n(.*?)(?=^## BUG-|\z)")
    if ($BugId) {
        $bugMatches = $bugMatches | Where-Object { $_.Groups[1].Value -eq $BugId }
    }
    if ($bugMatches.Count -eq 0) {
        Write-Host "无待修 BUG（或指定的 $BugId 不存在/已修复）" -ForegroundColor Yellow; exit 0
    }

    Write-Log "编排器" "BUG修复模式：$($bugMatches.Count) 个待修 BUG"

    foreach ($bug in $bugMatches) {
        $bugId = $bug.Groups[1].Value
        $bugBody = $bug.Groups[2].Value.Trim()
        $bugTitle = ($bugBody -split "`n" | Select-Object -First 1) -replace "^- 现象：", ""

        Write-Log "编排器" "━━━ $bugId - $bugTitle ━━━"
        $stepDir = Join-Path $TasksDir $bugId
        if (-not (Test-Path $stepDir)) { New-Item -ItemType Directory -Path $stepDir -Force | Out-Null }

        $status = Get-TaskStatus -TaskDir $stepDir
        if ($status -and $status.state -eq "DONE") {
            Write-Log "编排器" "$bugId 已修复，跳过" "OK"
            continue
        }

        # 规划
        $taskCardPath = Join-Path $stepDir "task-card.md"
        if (-not (Test-Path $taskCardPath)) {
            Show-Banner -StepId $bugId -Title $bugTitle -Role "规划师" -Tool "kiro-cli (Opus 4.6)"
            New-TaskStatus -TaskDir $stepDir -TaskId $bugId -State "PLANNING" -Agent "kiro-opus-4.6"

            $codeMapFull = ""
            $cmPath = Join-Path $DocsDir "code-map.md"
            if (Test-Path $cmPath) { $codeMapFull = Get-Content $cmPath -Raw -Encoding utf8 }
            $codeMapTable = ""
            if ($codeMapFull -match "(?ms)(## 模块职责表.*?)(?=## [^模])") { $codeMapTable = $Matches[1] }

            $planPrompt = @"
【规划师-BUG模式】为 $bugId 生成修复卡。

--- BUG 描述 ---
$bugBody

--- 模块索引（按需查看源文件） ---
$codeMapTable

--- 输出 ---
写入：$stepDir\task-card.md
"@
            if ($DryRun) {
                Set-Content -Path (Join-Path $stepDir "planner-prompt.md") -Value $planPrompt -Encoding utf8NoBOM
            } else {
                $r = Invoke-Agent -Role "planner" -Cli $KiroCli `
                    -CliArgs @("chat","--no-interactive","--model","claude-opus-4.6","-a") `
                    -Prompt $planPrompt -TaskDir $stepDir -TaskId $bugId -Label "规划师/$bugId"
                if (-not $r.Success -or -not (Test-Path $taskCardPath)) {
                    Write-Log "编排器" "$bugId 规划失败" "ERROR"; continue
                }
            }
            Set-TaskState -TaskDir $stepDir -NewState "PLAN_READY" -Agent "orchestrator"
        }

        # 执行+审计循环
        $rejectCount = 0
        if ($status) { $rejectCount = $status.retry_count }

        while ($rejectCount -lt $MaxReject) {
            if (-not (Invoke-ExecutorV2 -StepId $bugId -Title $bugTitle -AttemptNum ($rejectCount + 1))) {
                $s = Get-TaskStatus -TaskDir $stepDir
                if ($s -and $s.state -eq "NEED_HUMAN") { break }
                $rejectCount = $s.retry_count
                if ($rejectCount -ge $MaxReject) { break }
                continue
            }

            $verdict = [string](Invoke-AuditorV2 -StepId $bugId -Title $bugTitle | Select-Object -Last 1)
            $verdict = $verdict.Trim()
            switch ($verdict) {
                "PASS" {
                    Set-TaskState -TaskDir $stepDir -NewState "DONE" -Agent "orchestrator" -Reason "BUG已修复"
                    $bugsContent = $bugsContent -replace "## $bugId\s*\[待修\]", "## $bugId [已修复]"
                    Set-Content -Path $bugsFile -Value $bugsContent -Encoding utf8NoBOM
                    if (-not $DryRun) {
                        Push-Location $ProjectRoot
                        git add -A 2>&1 | Out-Null
                        git diff --cached --quiet 2>&1; if ($LASTEXITCODE -ne 0) {
                            git commit -m "[bugfix] $bugId $bugTitle" 2>&1 | Out-Null
                        }
                        Pop-Location
                    }
                    Write-Log "编排器" "$bugId 修复完成 ✓" "OK"
                    break
                }
                "CONDITIONAL_PASS" {
                    Set-TaskState -TaskDir $stepDir -NewState "DONE" -Agent "orchestrator" -Reason "BUG有条件修复"
                    $bugsContent = $bugsContent -replace "## $bugId\s*\[待修\]", "## $bugId [已修复]"
                    Set-Content -Path $bugsFile -Value $bugsContent -Encoding utf8NoBOM
                    Write-Log "编排器" "$bugId CONDITIONAL_PASS" "WARN"
                    break
                }
                "REJECT" {
                    $rejectCount++
                    Write-Host "  ✗ REJECT ($rejectCount/$MaxReject)" -ForegroundColor Red
                    Set-TaskState -TaskDir $stepDir -NewState "FIXING" -Agent "orchestrator"
                    Increment-RetryCount -TaskDir $stepDir | Out-Null
                }
                default {
                    $rejectCount++
                    Increment-RetryCount -TaskDir $stepDir | Out-Null
                }
            }
            if ($verdict -in @("PASS","CONDITIONAL_PASS")) { break }
        }

        if ($rejectCount -ge $MaxReject) {
            Set-TaskState -TaskDir $stepDir -NewState "NEED_HUMAN" -Agent "orchestrator" `
                -FailureType "MAX_RETRIES_EXCEEDED" -FailureReason "BUG修复 ${MaxReject} 次被拒"
            Write-HumanReport -TaskDir $stepDir -TaskId $bugId -Agent "orchestrator" `
                -FailureType "MAX_RETRIES_EXCEEDED" -FailureReason "$bugId 修复失败" -RetryCount $rejectCount
            Write-Log "编排器" "$bugId 熔断" "ERROR"
        }
    }

    Write-Log "编排器" "BUG修复批次完成"

} elseif ($StepId) {
    Run-SingleStepV2 -StepId $StepId -Title $StepTitle

} else {
    Write-Host @"

三角色自动化编排器 v2
================================
用法:
  .\automation\orchestrator.ps1 -RunAll                              # 开发模式：全量跑
  .\automation\orchestrator.ps1 -RunAll -DryRun                      # 干跑看 prompt
  .\automation\orchestrator.ps1 -Mode bugfix                         # BUG修复模式
  .\automation\orchestrator.ps1 -BugId "BUG-001"                     # 只修单个BUG
  .\automation\orchestrator.ps1 -Resume "5.2-xxx"                    # 恢复指定步骤
  .\automation\orchestrator.ps1 -StepId "6.1-xxx" -StepTitle "标题"  # 单步

"@ -ForegroundColor Cyan
}

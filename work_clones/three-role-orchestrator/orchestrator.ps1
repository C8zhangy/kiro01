#Requires -Version 5.1
<#
.SYNOPSIS
    三角色自动化编排器 v2 — 集成防卡壳控制层
.DESCRIPTION
    基于 orchestrator.ps1 的增强版本，集成：
    - 统一状态机 (status.json)
    - Agent Runner (超时/心跳/失败检测)
    - 失败分类与自动恢复
    - 审计闭环 (fix_prompt 自动生成)
    - NEED_HUMAN 报告
.USAGE
    .\orchestrator_v2.ps1 -RunAll
    .\orchestrator_v2.ps1 -StepId "5.2-intake-panel" -StepTitle "样本入库面板"
    .\orchestrator_v2.ps1 -RunAll -DryRun
    .\orchestrator_v2.ps1 -Resume "5.2-intake-panel"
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
# 路径配置
# ============================================================
# 自动检测项目根目录：编排器所在目录的父目录即为项目根
$AutomationDir = $PSScriptRoot
$ProjectRoot   = Split-Path $AutomationDir -Parent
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
    # 尝试常见安装路径
    $defaultPath = Join-Path $env:LOCALAPPDATA "Kiro-Cli\kiro-cli.exe"
    if (Test-Path $defaultPath) { $KiroCli = $defaultPath }
    else { Write-Warning "kiro-cli 未找到，请确保已安装并加入 PATH" }
}

# 确保目录存在
@($TasksDir, $LogDir, $DevStepsDir, $ArchiveDir) | ForEach-Object {
    if (-not (Test-Path $_)) { New-Item -ItemType Directory -Path $_ -Force | Out-Null }
}

# ============================================================
# 加载模块
# ============================================================
. (Join-Path $ModulesDir "state_manager.ps1")
. (Join-Path $ModulesDir "agent_runner.ps1")
. (Join-Path $ModulesDir "failure_classifier.ps1")
. (Join-Path $ModulesDir "prompt_builder.ps1")
. (Join-Path $ModulesDir "report_writer.ps1")

# ============================================================
# 自动启动 watchdog（后台进程，随编排器启动）
# ============================================================
$watchdogScript = Join-Path $ModulesDir "watchdog.ps1"
$existingWatchdog = Get-Process -Name "pwsh" -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -match "watchdog\.ps1"
}
if (-not $existingWatchdog) {
    $wdProc = Start-Process pwsh -ArgumentList "-ExecutionPolicy Bypass -File `"$watchdogScript`"" `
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
# 内容提取（复用自 v1）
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

function Extract-CodeMapModules {
    param([string[]]$Modules, [int]$MaxLines = 150)
    $cmPath = Join-Path $DocsDir "code-map.md"
    if (-not (Test-Path $cmPath)) { return "(code-map 尚未创建)" }
    $content = Get-Content $cmPath -Raw -Encoding utf8
    if ($Modules.Count -eq 0) {
        # 无指定模块时返回全文，但截断到 MaxLines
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
    # 提取第2节（依赖检查）中的模块名
    $pattern = "(?ms)## 2[\.\s、．].*?(?=## \d|\z)"
    if ($content -match $pattern) {
        $section = $Matches[0]
        # 匹配 src/ 路径中的模块名，如 src/retrieval/ → retrieval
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
        # 匹配 "## 3." 或 "## 3 " 或 "## 3、" 等中文编号格式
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
    # 清理 ANSI 转义码
    $Text = $Text -replace '\x1b\[[0-9;]*m', ''
    $Text = $Text -replace '\[0m|\[32m|\[31m|\[38;5;\d+m|\[1G', ''
    # 取最后30行，逐行从末尾向前找独立verdict关键字（避免正文中 "REJECT累计：0" 等误匹配）
    $lines = $Text -split "`n" | Select-Object -Last 30
    for ($i = $lines.Count - 1; $i -ge 0; $i--) {
        $line = $lines[$i].Trim()
        # 整行就是 verdict（允许前后空白、标点、markdown加粗）
        if ($line -match "^\s*\*{0,2}CONDITIONAL_PASS\*{0,2}\s*$") { return "CONDITIONAL_PASS" }
        if ($line -match "^\s*\*{0,2}REJECT\*{0,2}\s*$") { return "REJECT" }
        if ($line -match "^\s*\*{0,2}PASS\*{0,2}\s*$") { return "PASS" }
    }
    # 兜底：在最后10行中做宽松匹配（独立单词边界）
    $lastTen = ($lines | Select-Object -Last 10) -join "`n"
    if ($lastTen -match "\bCONDITIONAL_PASS\b") { return "CONDITIONAL_PASS" }
    if ($lastTen -match "\bREJECT\b") { return "REJECT" }
    if ($lastTen -match "\bPASS\b") { return "PASS" }
    # 最后兜底：搜索全文中"结论"行
    if ($Text -match "结论[：:]\s*\*{0,2}(CONDITIONAL_PASS|REJECT|PASS)\*{0,2}") { return $Matches[1] }
    return "UNKNOWN"
}

# ============================================================
# 复杂度路由（同 v1 逻辑）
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

    # GPT 额度检测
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

    # 初始化或更新状态
    $status = Get-TaskStatus -TaskDir $stepDir
    if (-not $status) {
        $status = New-TaskStatus -TaskDir $stepDir -TaskId $StepId -State "PLANNING" -Agent "kiro-opus-4.6" -Step "planning"
    } else {
        Set-TaskState -TaskDir $stepDir -NewState "PLANNING" -Agent "kiro-opus-4.6" -Reason "开始规划"
    }

    $devStepFile = if ($DevStepsFile) { $DevStepsFile } else { Get-DevStepFile -StepId $StepId }
    $stepParagraph = Extract-StepParagraph -FilePath $devStepFile -StepId $StepId
    $codeMapSnippet = ""
    $stageNum = ($StepId -split '\.')[0]
    $stepNum = (($StepId -split '\.')[1] -split '-')[0]
    if ($stageNum -ne "1" -or $stepNum -ne "1") {
        $codeMapSnippet = Extract-CodeMapModules -Modules @()
    }
    $quickref = Get-QuickrefContent -Role "planner"

    $prompt = @"
【规划者】为步骤 $StepId ($Title) 生成 task-card.md。
以下规则已完整提供，无需再读任何 quickref/instructions 文件。

--- 规则 ---
$quickref

--- 当前步骤需求 ---
$stepParagraph

--- code-map（已有模块） ---
$codeMapSnippet

--- 输出 ---
写入：$stepDir\task-card.md
时间：$(& $Timestamp)
"@

    if ($DryRun) {
        Set-Content -Path (Join-Path $stepDir "planner-prompt.md") -Value $prompt -Encoding utf8NoBOM
        Write-Log "规划师" "[DRY RUN]"; return $true
    }

    # 使用 agent_runner
    $result = Invoke-Agent -Role "planner" -Cli $KiroCli `
        -CliArgs @("chat","--no-interactive","--model","claude-opus-4.6","-a") `
        -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "规划师/kiro-cli"

    $taskCardPath = Join-Path $stepDir "task-card.md"
    if ($result.Success -and (Test-Path $taskCardPath)) {
        Write-Log "规划师" "task-card.md 生成完毕" "OK"
        Set-TaskState -TaskDir $stepDir -NewState "PLAN_READY" -Agent "orchestrator" -Reason "task-card 已生成"
        return $true
    }

    # 失败处理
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

    $taskCardContent = Get-Content $taskCardPath -Raw -Encoding utf8
    $depModules = Extract-TaskCardDependencies -TaskCardPath $taskCardPath
    $codeMapSnippet = Extract-CodeMapModules -Modules $depModules
    $quickref = Get-QuickrefContent -Role "executor"

    $auditFeedback = ""
    if ($AttemptNum -gt 1) {
        $auditPath = Join-Path $stepDir "audit.md"
        $auditFeedback = Extract-AuditSection9 -AuditPath $auditPath
    }

    # 检查是否有 fix_prompt
    $fixPromptPath = Join-Path $stepDir "fix_prompt.md"
    $useFixPrompt = ($AttemptNum -gt 1 -and (Test-Path $fixPromptPath))

    if ($useFixPrompt) {
        $prompt = Get-Content $fixPromptPath -Raw -Encoding utf8
    } else {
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

--- 依赖模块接口（code-map摘要） ---
$codeMapSnippet
$(if ($auditFeedback) { @"

--- 审计修复指令（第${AttemptNum}次返工） ---
$auditFeedback
"@ })

--- 完成后 ---
1. 代码写入 src/ 对应文件
2. 写入 $stepDir\self-check.md
"@
    }

    # 追加约束（如果之前有失败）
    $status = Get-TaskStatus -TaskDir $stepDir
    if ($status -and $status.failure_type) {
        $prompt = Build-ConstrainedPrompt -OriginalPrompt $prompt -FailureType $status.failure_type
    }

    if ($DryRun) {
        Set-Content -Path (Join-Path $stepDir "executor-prompt.md") -Value $prompt -Encoding utf8NoBOM
        Write-Log "执行者" "[DRY RUN] ($executor)"; return $true
    }

    # 记录执行前文件状态
    $beforeTime = Get-Date

    # 调用 agent
    $result = $null
    if ($executor -eq "kiro") {
        $result = Invoke-Agent -Role "executor" -Cli $KiroCli `
            -CliArgs @("chat","--no-interactive","--model","claude-sonnet-4.6","-a") `
            -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "执行者/kiro-cli"
    } else {
        $result = Invoke-CodexAgent -Prompt $prompt -TaskDir $stepDir -ProjectRoot $ProjectRoot -TaskId $StepId
        # codex 失败 → 降级到 kiro
        if (-not $result.Success -and $result.FailureType -ne "AUTH_ERROR") {
            Set-CodexCooldown
            Write-Host "  [codex失败] 降级到 Sonnet 4.6..." -ForegroundColor Yellow
            $result = Invoke-Agent -Role "executor" -Cli $KiroCli `
                -CliArgs @("chat","--no-interactive","--model","claude-sonnet-4.6","-a") `
                -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "执行者/kiro-降级"
        }
    }

    # 检查结果
    if ($result.Success) {
        # 验证 self-check 存在且非模板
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

        # 检查是否有实际文件变化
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

    # 失败处理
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

    # 调用 codebuddy
    $result = Invoke-Agent -Role "auditor" -Cli "codebuddy" `
        -CliArgs @("-p", "-y", "--model", "glm-5.1") `
        -Prompt $prompt -TaskDir $stepDir -TaskId $StepId -Label "审计员/codebuddy"

    if (-not $result.Success) {
        $failureType = if ($result.FailureType) { $result.FailureType } else { "PROCESS_EXITED_WITH_ERROR" }
        Write-Log "审计员" "调用失败: $failureType" "ERROR"

        if ($failureType -eq "AUTH_ERROR") {
            Set-TaskState -TaskDir $stepDir -NewState "NEED_HUMAN" -Agent "codebuddy" `
                -FailureType "AUTH_ERROR" -FailureReason "codebuddy 认证/额度问题"
            Write-HumanReport -TaskDir $stepDir -TaskId $StepId -Agent "codebuddy-glm-5.1" `
                -FailureType "AUTH_ERROR" -FailureReason "CodeBuddy token 可能已用完"
            return "ERROR"
        }
        return "ERROR"
    }

    # 写入 audit.md（始终用最新结果覆盖，避免读到旧缓存）
    $auditPath = Join-Path $stepDir "audit.md"
    if ($result.OutputText) {
        Set-Content -Path $auditPath -Value $result.OutputText -Encoding utf8NoBOM
    }

    # 解析结果 — 优先从 stdout 解析（最新），fallback 到文件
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
            # 自动生成修复 prompt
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
# 归档（复用 v1 逻辑）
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

    # 检查归档
    $stageNum = ($StepId -split '\.')[0]
    $archivePath = Join-Path $ArchiveDir "stage-$stageNum" $StepId
    if (Test-Path $archivePath) {
        Write-Log "编排器" "$StepId 已归档，跳过" "OK"
        return $true
    }

    # 读取/初始化状态
    if (-not (Test-Path $stepDir)) { New-Item -ItemType Directory -Path $stepDir -Force | Out-Null }
    $status = Get-TaskStatus -TaskDir $stepDir
    if (-not $status) {
        # status.json 不存在，根据已有文件推断初始状态
        $taskCardExists = Test-Path (Join-Path $stepDir "task-card.md")
        $initState = if ($taskCardExists) { "PLAN_READY" } else { "PENDING" }
        $status = New-TaskStatus -TaskDir $stepDir -TaskId $StepId -State $initState -Agent "orchestrator" -Step "init"
        Write-Log "编排器" "$StepId 初始化 status.json (state=$initState)"
    }
    if ($status) {
        $state = $status.state
        # 终结状态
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

    # 确定从哪个阶段继续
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

    # 规划
    if ($needPlanning) {
        if (-not (Invoke-PlannerV2 -StepId $StepId -Title $Title)) { return $false }
    }

    # 执行+审计循环
    $rejectCount = if ($status) { $status.retry_count } else { 0 }

    while ($rejectCount -lt $MaxReject) {
        # 执行
        if (-not $startFromAudit) {
            if (-not (Invoke-ExecutorV2 -StepId $StepId -Title $Title -AttemptNum ($rejectCount + 1))) {
                # 检查是否 NEED_HUMAN
                $s = Get-TaskStatus -TaskDir $stepDir
                if ($s -and $s.state -eq "NEED_HUMAN") { return $false }
                # 无 task-card 等不可恢复错误 → 直接退出（防止死循环）
                $taskCardPath2 = Join-Path $stepDir "task-card.md"
                if (-not (Test-Path $taskCardPath2)) {
                    Write-Log "编排器" "$StepId 无 task-card，无法继续" "ERROR"
                    return $false
                }
                # 可能是临时失败，允许循环重试
                $rejectCount = if ($s) { $s.retry_count } else { $rejectCount + 1 }
                if ($rejectCount -ge $MaxReject) { break }
                continue
            }
        }
        $startFromAudit = $false

        # 审计
        $verdict = [string](Invoke-AuditorV2 -StepId $StepId -Title $Title | Select-Object -Last 1)
        $verdict = $verdict.Trim()
        switch ($verdict) {
            "PASS" {
                Set-TaskState -TaskDir $stepDir -NewState "DONE" -Agent "orchestrator" -Reason "审计通过"
                Write-FinalReport -TaskDir $stepDir -TaskId $StepId -Title $Title -TotalRetries $rejectCount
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
                # fix_prompt 已在 Invoke-AuditorV2 中生成
                Set-TaskState -TaskDir $stepDir -NewState "FIXING" -Agent "orchestrator" -Reason "第${rejectCount}次返工"
            }
            "ERROR" {
                $s = Get-TaskStatus -TaskDir $stepDir
                if ($s -and $s.state -eq "NEED_HUMAN") { return $false }
                Write-Log "编排器" "审计异常" "ERROR"
                return $false
            }
        }
    }

    # 熔断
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
    # 恢复模式：从指定步骤继续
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
        Write-Host "请先创建 stages-index.json" -ForegroundColor Red; exit 1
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
            # 检查是否 NEED_HUMAN（不一定要停）
            $s = Get-TaskStatus -TaskDir (Join-Path $TasksDir $step.id)
            if ($s -and $s.state -eq "NEED_HUMAN") {
                Write-Log "编排器" "$($step.id) NEED_HUMAN，跳过继续下一步" "WARN"
                continue
            }
            Write-Log "编排器" "$($step.id) 失败，停止" "ERROR"
            break
        }
    }

    if ($fail -eq 0 -and $currentStage) { Invoke-Archive -StageNum $currentStage }
    Write-Log "编排器" "完成: 成功=$ok 失败=$fail"

    # ---- 自动打包：全量成功后运行 build 脚本（如有） ----
    if ($fail -eq 0 -and -not $DryRun) {
        $buildBat = Join-Path $ProjectRoot "build.bat"
        if (Test-Path $buildBat) {
            Write-Log "编排器" "全量完成，开始自动打包..."
            $buildResult = & cmd /c "`"$buildBat`"" 2>&1
            $buildExit = $LASTEXITCODE
            if ($buildExit -eq 0) {
                Write-Log "编排器" "打包成功 (exit=0)" "OK"
            } else {
                Write-Log "编排器" "打包失败 (exit=$buildExit)" "ERROR"
                $buildResult | Select-Object -Last 20 | ForEach-Object { Write-Log "打包" $_ "ERROR" }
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

    # 解析 bugs.md 中待修的 BUG
    $bugMatches = [regex]::Matches($bugsContent, "(?ms)^## (BUG-\d+)\s*\[待修\]\s*\n(.*?)(?=^## BUG-|\z)")
    if ($BugId) {
        $bugMatches = $bugMatches | Where-Object { $_.Groups[1].Value -eq $BugId }
    }
    if ($bugMatches.Count -eq 0) {
        Write-Host "无待修 BUG（或指定的 $BugId 不存在/已修复）" -ForegroundColor Yellow; exit 0
    }

    Write-Log "编排器" "BUG修复模式：$($bugMatches.Count) 个待修 BUG"
    $bugQuickref = Get-Content (Join-Path $DocsDir "bugfix-quickref.md") -Raw -Encoding utf8

    foreach ($bug in $bugMatches) {
        $bugId = $bug.Groups[1].Value
        $bugBody = $bug.Groups[2].Value.Trim()
        $bugTitle = ($bugBody -split "`n" | Select-Object -First 1) -replace "^- 现象：", ""

        Write-Log "编排器" "━━━ $bugId - $bugTitle ━━━"
        $stepDir = Join-Path $TasksDir $bugId
        if (-not (Test-Path $stepDir)) { New-Item -ItemType Directory -Path $stepDir -Force | Out-Null }

        # 检查是否已完成
        $status = Get-TaskStatus -TaskDir $stepDir
        if ($status -and $status.state -eq "DONE") {
            Write-Log "编排器" "$bugId 已修复，跳过" "OK"
            continue
        }

        # --- 规划（只传 BUG 描述 + code-map 模块表） ---
        $taskCardPath = Join-Path $stepDir "task-card.md"
        if (-not (Test-Path $taskCardPath)) {
            Show-Banner -StepId $bugId -Title $bugTitle -Role "规划师" -Tool "kiro-cli (Opus 4.6)"
            New-TaskStatus -TaskDir $stepDir -TaskId $bugId -State "PLANNING" -Agent "kiro-opus-4.6"

            # 精简 code-map：只取模块职责表
            $codeMapFull = Get-Content (Join-Path $DocsDir "code-map.md") -Raw -Encoding utf8
            $codeMapTable = ""
            if ($codeMapFull -match "(?ms)(## 模块职责表.*?)(?=## [^模])") { $codeMapTable = $Matches[1] }

            $planPrompt = @"
【规划师-BUG模式】为 $bugId 生成修复卡。

--- 规则（精简） ---
$($bugQuickref -replace "(?ms)## 执行者.*", "")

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

        # --- 执行+审计循环（复用 Run-SingleStepV2 的逻辑） ---
        # 从 PLAN_READY 开始走标准的 执行→审计 循环
        $rejectCount = 0
        if ($status) { $rejectCount = $status.retry_count }

        while ($rejectCount -lt $MaxReject) {
            # 执行
            if (-not (Invoke-ExecutorV2 -StepId $bugId -Title $bugTitle -AttemptNum ($rejectCount + 1))) {
                $s = Get-TaskStatus -TaskDir $stepDir
                if ($s -and $s.state -eq "NEED_HUMAN") { break }
                $rejectCount = $s.retry_count
                if ($rejectCount -ge $MaxReject) { break }
                continue
            }

            # 审计
            $verdict = [string](Invoke-AuditorV2 -StepId $bugId -Title $bugTitle | Select-Object -Last 1)
            $verdict = $verdict.Trim()
            switch ($verdict) {
                "PASS" {
                    Set-TaskState -TaskDir $stepDir -NewState "DONE" -Agent "orchestrator" -Reason "BUG已修复"
                    # 更新 bugs.md 状态
                    $bugsContent = $bugsContent -replace "\[$bugId\]\s*\[待修\]", "[$bugId] [已修复]"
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
                    Write-Log "编排器" "BUG $bugId REJECT $rejectCount/$MaxReject" "WARN"
                    Set-TaskState -TaskDir $stepDir -NewState "FIXING" -Agent "orchestrator"
                    Increment-RetryCount -TaskDir $stepDir | Out-Null
                }
                default {
                    # ERROR 或无法解析 → 计入 reject 防止无限循环
                    $rejectCount++
                    Write-Log "编排器" "审计异常/无法解析($verdict)，计为失败 ($rejectCount/$MaxReject)" "ERROR"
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

    # ---- 自动打包：如有 BUG 修复成功则运行 build 脚本（如有） ----
    $anyFixed = $bugsContent -match "\[已修复\]"
    if ($anyFixed -and -not $DryRun) {
        $buildBat = Join-Path $ProjectRoot "build.bat"
        if (Test-Path $buildBat) {
            Write-Log "编排器" "BUG修复完成，开始自动打包..."
            $buildResult = & cmd /c "`"$buildBat`"" 2>&1
            $buildExit = $LASTEXITCODE
            if ($buildExit -eq 0) {
                Write-Log "编排器" "打包成功 (exit=0)" "OK"
            } else {
                Write-Log "编排器" "打包失败 (exit=$buildExit)" "ERROR"
                $buildResult | Select-Object -Last 20 | ForEach-Object { Write-Log "打包" $_ "ERROR" }
            }
        }
    }

} elseif ($StepId) {
    Run-SingleStepV2 -StepId $StepId -Title $StepTitle

} else {
    Write-Host @"

三角色自动化编排器 v2 (增强版)
================================
用法:
  .\orchestrator_v2.ps1 -RunAll                              # 开发模式：全量跑
  .\orchestrator_v2.ps1 -RunAll -DryRun                      # 干跑看 prompt
  .\orchestrator_v2.ps1 -Mode bugfix                         # BUG修复模式：修所有待修BUG
  .\orchestrator_v2.ps1 -BugId "BUG-001"                     # 只修单个BUG
  .\orchestrator_v2.ps1 -Resume "5.2-intake-panel"           # 恢复指定步骤
  .\orchestrator_v2.ps1 -StepId "6.1-pipeline" -StepTitle "全流程"  # 单步

增强功能:
  - status.json 统一状态机（16种状态）
  - heartbeat.json 心跳监控
  - 失败分类与自动恢复策略
  - 审计拒绝自动生成 fix_prompt.md
  - NEED_HUMAN 自动生成 human_report.md
  - codex 超时兜底 + 自动降级
  - watchdog 独立监控（另启: modules\watchdog.ps1）

"@ -ForegroundColor Cyan
}

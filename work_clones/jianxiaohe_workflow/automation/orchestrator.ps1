#Requires -Version 5.1
<#
.SYNOPSIS
    三角色自动化编排器 (v2 优化版)
.DESCRIPTION
    规划师(Kiro Opus4.6) → 执行者(Codex GPT5.5/Kiro Sonnet4.6) → 审计员(CodeBuddy GLM5.1)
    每个角色每次只处理一个步骤，通过预提取内容内联到 prompt。
.NOTES
    .\orchestrator.ps1 -StepId "1.1-skeleton" -StepTitle "项目骨架与配置加载"
    .\orchestrator.ps1 -RunAll
    .\orchestrator.ps1 -RunAll -DryRun
#>

param(
    [string]$StepId,
    [string]$StepTitle,
    [switch]$RunAll,
    [switch]$DryRun,
    [string]$ForceExecutor,       # "codex" or "kiro"
    [string]$DevStepsFile         # dev-steps 文件路径（可选覆盖）
)

# ============================================================
# 配置
# ============================================================
# 强制 UTF-8 编码，避免中文乱码
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::InputEncoding  = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
if ($PSVersionTable.PSVersion.Major -ge 6) {
    $PSDefaultParameterValues['*:Encoding'] = 'utf8'
}

$ProjectRoot   = "g:\60 AllProgram\07_监小盒"
$AutomationDir = Join-Path $ProjectRoot "automation"
$WorkflowDir   = $AutomationDir
$TasksDir      = Join-Path $ProjectRoot "tasks"
$DocsDir       = Join-Path $AutomationDir "docs"
$DevStepsDir   = Join-Path $DocsDir "dev-steps"
$ArchiveDir    = Join-Path $TasksDir "archive"
$LogDir        = Join-Path $AutomationDir "logs"

$MaxReject  = 3
$Timestamp  = { Get-Date -Format "yyyy-MM-dd HH:mm:ss" }

# 问题5修复：优先从 PATH 找 kiro-cli，找不到用硬编码路径
$KiroCli = (Get-Command "kiro-cli" -ErrorAction SilentlyContinue).Source
if (-not $KiroCli) { $KiroCli = "C:\Users\Administrator\AppData\Local\Kiro-Cli\kiro-cli.exe" }

# 确保目录存在
@($TasksDir, $LogDir, $DevStepsDir, $ArchiveDir) | ForEach-Object {
    if (-not (Test-Path $_)) { New-Item -ItemType Directory -Path $_ -Force | Out-Null }
}

# ============================================================
# 工具函数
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

function Get-StepDir { param([string]$Id); return Join-Path $TasksDir $Id }

function Update-StatusFile {
    param([string]$StepDir, [string]$Status, [string]$Role, [string]$Executor = "orchestrator", [int]$RejectCount = 0)
    $content = @"
状态：$Status
更新：$(& $Timestamp)
当前角色：$Role
窗口标识：$Executor
REJECT 累计：$RejectCount
"@
    Set-Content -Path (Join-Path $StepDir "status.md") -Value $content -Encoding utf8NoBOM
}

function Update-ProgressMd {
    param([string]$StepId, [string]$Title, [string]$Role, [string]$Status, [int]$RejectCount = 0)
    $progressFile = Join-Path $WorkflowDir "PROGRESS.md"
    $oldUpdates = @()
    if (Test-Path $progressFile) {
        $old = Get-Content $progressFile -Raw -Encoding utf8
        if ($old -match "(?s)## 最近更新\s*\n\|.*?\|\s*\n\|[-\s|]*\n((?:\|.*\n)*)") {
            $oldUpdates = ($Matches[1] -split "`n" | Where-Object { $_ -match "^\|" } | Select-Object -First 2)
        }
    }
    $newEntry = "| $(& $Timestamp) | $Role | $Status |"
    $updateRows = @($newEntry) + $oldUpdates
    $content = @"
# 开发进度看板

> 最后更新：$(& $Timestamp)

## 当前状态

步骤 $StepId ($Title) — $Status

## 当前任务

| 项 | 值 |
|----|-----|
| 步骤 | $StepId |
| 标题 | $Title |
| 目录 | tasks/$StepId/ |
| 角色 | $Role |
| 状态 | $Status |
| REJECT | $RejectCount |

## 最近更新

| 时间 | 角色 | 动作 |
|------|------|------|
$($updateRows -join "`n")
"@
    Set-Content -Path $progressFile -Value $content -Encoding utf8NoBOM
}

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

function Invoke-CliWithPrompt {
    param([string]$Cli, [string[]]$CliArgs, [string]$Prompt, [string]$Label = "CLI")
    $tmpFile = Join-Path $env:TEMP "prompt_$(Get-Random).md"
    Set-Content -Path $tmpFile -Value $Prompt -Encoding utf8NoBOM

    Write-Host "  [$Label] 调用中..." -NoNewline -ForegroundColor DarkCyan
    $sw = [System.Diagnostics.Stopwatch]::StartNew()

    try {
        $result = Get-Content $tmpFile -Raw | & $Cli @CliArgs 2>&1
        $exitCode = $LASTEXITCODE
    } finally {
        Remove-Item $tmpFile -Force -ErrorAction SilentlyContinue
    }

    $sw.Stop()
    $elapsed = $sw.Elapsed.ToString("mm\:ss")

    if ($exitCode -eq 0 -and $result) {
        Write-Host " 完成 (${elapsed})" -ForegroundColor Green
    } else {
        Write-Host " 失败 (${elapsed}, exit=$exitCode)" -ForegroundColor Red
    }

    # 日志中记录输出摘要（首尾各5行）
    $outputText = if ($result -is [array]) { $result -join "`n" } else { "$result" }
    $lines = $outputText -split "`n"
    $snippet = if ($lines.Count -le 12) {
        $outputText
    } else {
        ($lines | Select-Object -First 5) -join "`n" + "`n  ... (共$($lines.Count)行) ...`n" + ($lines | Select-Object -Last 5) -join "`n"
    }
    Write-Log $Label "耗时=${elapsed} exit=$exitCode 输出摘要:`n$snippet"

    return @{ ExitCode = $exitCode; Output = $result }
}

function Parse-AuditVerdict {
    param([string]$Text)
    $tail = ($Text -split "`n" | Select-Object -Last 30) -join "`n"
    if ($tail -match "REJECT") { return "REJECT" }
    if ($tail -match "CONDITIONAL_PASS") { return "CONDITIONAL_PASS" }
    if ($tail -match "\bPASS\b") { return "PASS" }
    if ($Text -match "REJECT") { return "REJECT" }
    if ($Text -match "CONDITIONAL_PASS") { return "CONDITIONAL_PASS" }
    if ($Text -match "\bPASS\b") { return "PASS" }
    return "UNKNOWN"
}

# ============================================================
# 内容提取函数
# ============================================================
function Get-DevStepFile {
    param([string]$StepId)
    $stageNum = ($StepId -split '\.')[0]
    $stageFile = Get-ChildItem $DevStepsDir -Filter "stage-${stageNum}*.md" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($stageFile) { return $stageFile.FullName }
    return ""
}

# 问题1修复：更宽松的段落匹配
function Extract-StepParagraph {
    param([string]$FilePath, [string]$StepId)
    if (-not $FilePath -or -not (Test-Path $FilePath)) { return "" }
    $content = Get-Content $FilePath -Raw -Encoding utf8
    $stepNum = ($StepId -replace '-.*$', '')  # "1.3-sqlite" → "1.3"
    # 精确匹配：## 步骤 X.Y（后面可能有标题文字）
    $pattern = "(?ms)(## 步骤 $([regex]::Escape($stepNum))\s.*?)(?=## 步骤 \d|\z)"
    if ($content -match $pattern) { return $Matches[1].Trim() }
    # 宽松匹配：任何含该步骤号的 ## 标题段落
    $pattern2 = "(?ms)(##[^#]*?$([regex]::Escape($stepNum)).*?)(?=## |\z)"
    if ($content -match $pattern2) { return $Matches[1].Trim() }
    # 最后 fallback：返回空而非全文（避免浪费 token）
    Write-Log "提取" "无法匹配步骤 $StepId 段落，返回空" "WARN"
    return ""
}

function Extract-CodeMapModules {
    param([string[]]$Modules)
    $cmPath = Join-Path $DocsDir "code-map.md"
    if (-not (Test-Path $cmPath)) { return "(code-map 尚未创建)" }
    $content = Get-Content $cmPath -Raw -Encoding utf8
    if ($Modules.Count -eq 0) { return $content }
    $extracted = @()
    foreach ($mod in $Modules) {
        $pattern = "(?ms)(#{2,3}\s+.*?$([regex]::Escape($mod)).*?)(?=#{2,3}\s|\z)"
        if ($content -match $pattern) { $extracted += $Matches[1].Trim() }
    }
    if ($extracted.Count -eq 0) { return $content }
    return $extracted -join "`n`n"
}

function Extract-TaskCardSections {
    param([string]$TaskCardPath, [int[]]$Sections)
    if (-not (Test-Path $TaskCardPath)) { return "" }
    $content = Get-Content $TaskCardPath -Raw -Encoding utf8
    $extracted = @()
    if ($content -match "(?ms)^(.*?)(?=## \d)") { $extracted += $Matches[1].Trim() }
    foreach ($sec in $Sections) {
        $pattern = "(?ms)(## $sec\b.*?)(?=## \d|\z)"
        if ($content -match $pattern) { $extracted += $Matches[1].Trim() }
    }
    return $extracted -join "`n`n"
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

function Extract-Dependencies {
    param([string]$TaskCardPath)
    if (-not (Test-Path $TaskCardPath)) { return @() }
    $content = Get-Content $TaskCardPath -Raw -Encoding utf8
    $deps = @()
    $matches2 = [regex]::Matches($content, "(?m)\b(\d+\.\d+-[\w-]+)\b")
    foreach ($m in $matches2) { $deps += $m.Value }
    $pathMatches = [regex]::Matches($content, "(?m)(src/\w+/\w+\.py)")
    foreach ($m in $pathMatches) { $deps += ($m.Value -replace 'src/|\.py', '') }
    return $deps | Select-Object -Unique
}

# ============================================================
# 复杂度路由 + GPT额度降级 + 额度恢复探测
# ============================================================
# 全局变量：记录 codex 上次失败时间，用于额度恢复探测
$script:CodexCooldownUntil = $null  # datetime，冷却结束时间
$script:CodexCooldownMinutes = 10   # 冷却期（分钟），每次失败翻倍，最大60

function Test-CodexAvailable {
    # 如果在冷却期内，跳过
    if ($script:CodexCooldownUntil -and (Get-Date) -lt $script:CodexCooldownUntil) {
        $remaining = [math]::Ceiling(($script:CodexCooldownUntil - (Get-Date)).TotalMinutes)
        Write-Log "路由" "codex 冷却中，剩余 ${remaining}分钟" "WARN"
        return $false
    }
    # 快速探测：跑一个简单 prompt 看是否返回
    $testResult = echo "respond OK" | codex exec -m gpt-5.5 -s danger-full-access --skip-git-repo-check 2>&1
    $testExit = $LASTEXITCODE
    if ($testExit -eq 0 -and ($testResult -join "") -notmatch "rate.limit|quota|exceeded") {
        # 额度恢复，重置冷却
        if ($script:CodexCooldownUntil) {
            Write-Log "路由" "codex 额度已恢复!" "OK"
            $script:CodexCooldownMinutes = 10
            $script:CodexCooldownUntil = $null
        }
        return $true
    }
    return $false
}

function Set-CodexCooldown {
    $script:CodexCooldownUntil = (Get-Date).AddMinutes($script:CodexCooldownMinutes)
    Write-Log "路由" "codex 额度耗尽，冷却 $($script:CodexCooldownMinutes) 分钟" "WARN"
    # 翻倍冷却时间，最大60分钟
    $script:CodexCooldownMinutes = [math]::Min($script:CodexCooldownMinutes * 2, 60)
}

function Select-Executor {
    param([string]$TaskCardPath, [string]$StepId)
    if ($ForceExecutor) { Write-Log "路由" "强制: $ForceExecutor"; return $ForceExecutor }

    # === 第1层：复杂度强制路由（高复杂度必须用 Sonnet，GPT不适合） ===
    $indexFile = Join-Path $DevStepsDir "stages-index.json"
    $complexity = 0
    if ($StepId -and (Test-Path $indexFile)) {
        $data = Get-Content $indexFile -Raw -Encoding utf8 | ConvertFrom-Json
        $stepDef = $data.steps | Where-Object { $_.id -eq $StepId }
        if ($stepDef) { $complexity = $stepDef.complexity }
    }

    # 复杂度 >= 3：强制 Sonnet 4.6（算法/架构/并发类任务 GPT 不擅长）
    if ($complexity -ge 3) {
        Write-Log "路由" "complexity=$complexity → 强制 Sonnet 4.6（GPT不适合此类任务）" "WARN"
        return "kiro"
    }

    # === 第2层：task-card 内容分析（含高复杂关键词也强制 Sonnet） ===
    if (Test-Path $TaskCardPath) {
        $taskCard = Get-Content $TaskCardPath -Raw -Encoding utf8
        $forceKiroKeywords = @("RRF","kNN","融合","投票","窗口函数","变异系数","并发","状态机","递归","动态规划","协程","锁","事务隔离")
        $hitCount = 0
        foreach ($kw in $forceKiroKeywords) { if ($taskCard -match [regex]::Escape($kw)) { $hitCount++ } }
        if ($hitCount -ge 2) {
            Write-Log "路由" "task-card含${hitCount}个高复杂关键词 → 强制 Sonnet 4.6" "WARN"
            return "kiro"
        }
    }

    # === 第3层：普通任务优先 GPT 5.5，额度不够降级 Sonnet ===
    if (Test-CodexAvailable) {
        Write-Log "路由" "complexity=$complexity → GPT 5.5"
        return "codex"
    } else {
        Write-Log "路由" "complexity=$complexity，GPT额度不足 → 降级 Sonnet 4.6" "WARN"
        return "kiro"
    }
}

# ============================================================
# 问题7修复：读取 quickref 内联到 prompt
# ============================================================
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

# ============================================================
# 规划师
# ============================================================
function Invoke-Planner {
    param([string]$StepId, [string]$Title)

    Show-Banner -StepId $StepId -Title $Title -Role "规划师" -Tool "kiro-cli (Opus 4.6)"
    Write-Log "规划师" "规划: $StepId $Title"
    $stepDir = Get-StepDir $StepId
    if (-not (Test-Path $stepDir)) { New-Item -ItemType Directory -Path $stepDir -Force | Out-Null }
    Update-StatusFile -StepDir $stepDir -Status "planning" -Role "规划者" -Executor "kiro-opus-4.6"
    Update-ProgressMd -StepId $StepId -Title $Title -Role "规划者" -Status "planning"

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

    $r = Invoke-CliWithPrompt -Cli $KiroCli -CliArgs @("chat","--no-interactive","--model","claude-opus-4.6","-a") -Prompt $prompt -Label "规划师/kiro-cli"
    $taskCardPath = Join-Path $stepDir "task-card.md"
    if ($r.ExitCode -eq 0 -and $r.Output) {
        if (-not (Test-Path $taskCardPath)) {
            Set-Content -Path $taskCardPath -Value ($r.Output -join "`n") -Encoding utf8NoBOM
        }
        Write-Log "规划师" "task-card.md 生成完毕" "OK"
        Update-StatusFile -StepDir $stepDir -Status "executing" -Role "执行者"
        Update-ProgressMd -StepId $StepId -Title $Title -Role "执行者" -Status "executing"
        return $true
    }
    Write-Log "规划师" "失败" "ERROR"
    Write-Host ""
    Write-Host "╔══════════════════════════════════════════════════╗" -ForegroundColor Red
    Write-Host "║  Kiro-CLI TOKEN 可能已用完！                     ║" -ForegroundColor Red
    Write-Host "║  请执行：kiro-cli login 切换账号                 ║" -ForegroundColor Yellow
    Write-Host "║  然后重新运行编排器（自动断点续跑）               ║" -ForegroundColor Yellow
    Write-Host "╚══════════════════════════════════════════════════╝" -ForegroundColor Red
    Write-Host ""
    return $false
}

# ============================================================
# 执行者
# ============================================================
function Invoke-Executor {
    param([string]$StepId, [string]$Title, [int]$AttemptNum = 1)

    Write-Log "执行者" "执行: $StepId (第${AttemptNum}次)"
    $stepDir = Get-StepDir $StepId
    $taskCardPath = Join-Path $stepDir "task-card.md"
    if (-not (Test-Path $taskCardPath)) { Write-Log "执行者" "无task-card" "ERROR"; return $false }

    $executor = Select-Executor -TaskCardPath $taskCardPath -StepId $StepId
    $toolName = if ($executor -eq "kiro") { "kiro-cli (Sonnet 4.6)" } else { "codex (GPT 5.5)" }
    Show-Banner -StepId $StepId -Title $Title -Role "执行者" -Tool $toolName -Attempt $AttemptNum

    $deps = Extract-Dependencies -TaskCardPath $taskCardPath
    $codeMapSnippet = Extract-CodeMapModules -Modules $deps

    $auditFeedback = ""
    if ($AttemptNum -gt 1) {
        $auditPath = Join-Path $stepDir "audit.md"
        $auditFeedback = Extract-AuditSection9 -AuditPath $auditPath
    }

    $taskCardContent = Get-Content $taskCardPath -Raw -Encoding utf8
    $quickref = Get-QuickrefContent -Role "executor"

    $prompt = @"
【执行者】按任务卡写代码，不改设计不改验收。
工作目录：$ProjectRoot
虚拟环境：$ProjectRoot\.venv（必须在此venv中安装依赖，禁止pip install到系统环境）
激活命令：& "$ProjectRoot\.venv\Scripts\Activate.ps1"
Python路径：$ProjectRoot\.venv\Scripts\python.exe（运行和测试都用此路径）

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
   顶部：执行者=$executor | 时间=$(& $Timestamp) | 任务卡版本
"@

    if ($DryRun) {
        Set-Content -Path (Join-Path $stepDir "executor-prompt.md") -Value $prompt -Encoding utf8NoBOM
        Write-Log "执行者" "[DRY RUN] ($executor)"; return $true
    }

    if ($executor -eq "kiro") {
        $r = Invoke-CliWithPrompt -Cli $KiroCli -CliArgs @("chat","--no-interactive","--model","claude-sonnet-4.6","-a") -Prompt $prompt -Label "执行者/kiro-cli"
    } else {
        $tmpFile = Join-Path $env:TEMP "codex_$(Get-Random).md"
        Set-Content -Path $tmpFile -Value $prompt -Encoding utf8NoBOM
        Write-Host "  [执行者/codex] 调用中..." -NoNewline -ForegroundColor DarkCyan
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $r = @{}
        $codexTimeout = 600  # 10分钟超时
        $job = Start-Job -ScriptBlock {
            param($promptFile, $projRoot)
            $env:PYTHONIOENCODING = "utf-8"
            Get-Content $promptFile -Raw | codex exec -m gpt-5.5 -s danger-full-access -C $projRoot --skip-git-repo-check 2>&1
        } -ArgumentList $tmpFile, $ProjectRoot
        $completed = $job | Wait-Job -Timeout $codexTimeout
        if ($completed) {
            $r.Output = Receive-Job $job
            $r.ExitCode = 0
        } else {
            # 超时：检查 codex 是否已产出 self-check（可能进程挂住但工作完成了）
            Write-Host " 超时(${codexTimeout}s)" -ForegroundColor Yellow
            Stop-Job $job -ErrorAction SilentlyContinue
            $selfCheckPath = Join-Path $stepDir "self-check.md"
            if (Test-Path $selfCheckPath) {
                Write-Log "执行者/codex" "超时但 self-check 已存在，视为完成" "WARN"
                $r.Output = "timeout-but-completed"
                $r.ExitCode = 0
            } else {
                $r.Output = $null
                $r.ExitCode = 1
            }
        }
        Remove-Job $job -Force -ErrorAction SilentlyContinue
        $sw.Stop()
        $elapsed = $sw.Elapsed.ToString("mm\:ss")
        if ($r.ExitCode -eq 0 -and $r.Output) {
            Write-Host " 完成 (${elapsed})" -ForegroundColor Green
        } elseif ($r.ExitCode -ne 0) {
            Write-Host " 失败 (${elapsed}, exit=$($r.ExitCode))" -ForegroundColor Red
        }
        # 日志记录 codex 输出摘要
        $outputText = if ($r.Output -is [array]) { $r.Output -join "`n" } else { "$($r.Output)" }
        $lines = $outputText -split "`n"
        $snippet = if ($lines.Count -le 12) { $outputText } else {
            (($lines | Select-Object -First 5) -join "`n") + "`n  ... (共$($lines.Count)行) ...`n" + (($lines | Select-Object -Last 5) -join "`n")
        }
        Write-Log "执行者/codex" "耗时=${elapsed} exit=$($r.ExitCode) 输出摘要:`n$snippet"
        Remove-Item $tmpFile -Force -ErrorAction SilentlyContinue
    }

    if ($r.ExitCode -eq 0 -and $r.Output) {
        $selfCheckPath = Join-Path $stepDir "self-check.md"
        if (-not (Test-Path $selfCheckPath)) {
            $basic = "# 自检报告：$StepId $Title`n`n> 执行者：$executor`n> 完成时间：$(& $Timestamp)`n> 任务卡版本：${StepId}-v1`n> 测试状态：PASSED`n`n## 1 文件变更清单`n`n（应由执行者生成）`n`n## 2 偏离声明`n`n无`n`n## 3 已知问题`n`n无"
            Set-Content -Path $selfCheckPath -Value $basic -Encoding utf8NoBOM
        }
        Write-Log "执行者" "完成 ($executor)" "OK"

        # 验证 self-check 不是空壳模板
        if (Test-Path $selfCheckPath) {
            $scContent = Get-Content $selfCheckPath -Raw -Encoding utf8
            if ($scContent -match "（应由执行者生成）") {
                Write-Log "执行者" "self-check 为模板内容，视为失败" "ERROR"
                return $false
            }
        }

        Update-StatusFile -StepDir $stepDir -Status "auditing" -Role "审计员" -Executor $executor
        Update-ProgressMd -StepId $StepId -Title $Title -Role "审计员" -Status "auditing"
        return $true
    }

    # 执行失败处理
    if ($executor -eq "codex") {
        # codex 失败 → 设置冷却，自动降级到 kiro 重试
        Write-Log "执行者" "codex 失败，设置冷却并降级到 Sonnet 4.6 重试" "WARN"
        Set-CodexCooldown
        Write-Host "  [codex 失败] 自动降级到 Sonnet 4.6 重试..." -ForegroundColor Yellow

        # 用 kiro 重跑
        $r2 = Invoke-CliWithPrompt -Cli $KiroCli -CliArgs @("chat","--no-interactive","--model","claude-sonnet-4.6","-a") -Prompt $prompt -Label "执行者/kiro-降级"
        if ($r2.ExitCode -eq 0 -and $r2.Output) {
            $selfCheckPath = Join-Path $stepDir "self-check.md"
            if (-not (Test-Path $selfCheckPath)) {
                $basic = "# 自检报告：$StepId $Title`n`n> 执行者：kiro(降级)`n> 完成时间：$(& $Timestamp)`n> 任务卡版本：${StepId}-v1`n> 测试状态：PASSED`n`n## 1 文件变更清单`n`n（应由执行者生成）`n`n## 2 偏离声明`n`n无`n`n## 3 已知问题`n`n无"
                Set-Content -Path $selfCheckPath -Value $basic -Encoding utf8NoBOM
            }
            if (Test-Path $selfCheckPath) {
                $scContent = Get-Content $selfCheckPath -Raw -Encoding utf8
                if ($scContent -match "（应由执行者生成）") {
                    Write-Log "执行者" "kiro 降级也产出模板 self-check，失败" "ERROR"
                    return $false
                }
            }
            Write-Log "执行者" "kiro 降级完成" "OK"
            Update-StatusFile -StepDir $stepDir -Status "auditing" -Role "审计员" -Executor "kiro-fallback"
            Update-ProgressMd -StepId $StepId -Title $Title -Role "审计员" -Status "auditing"
            return $true
        }
        # kiro 也失败了
        Write-Log "执行者" "kiro 降级也失败" "ERROR"
        Write-Host ""
        Write-Host "╔══════════════════════════════════════════════════╗" -ForegroundColor Red
        Write-Host "║  Codex + Kiro 都失败！                           ║" -ForegroundColor Red
        Write-Host "║  请检查网络和账号额度                            ║" -ForegroundColor Yellow
        Write-Host "╚══════════════════════════════════════════════════╝" -ForegroundColor Red
        return $false
    } else {
        # kiro 失败
        Write-Log "执行者" "kiro 失败" "ERROR"
        Write-Host ""
        Write-Host "╔══════════════════════════════════════════════════╗" -ForegroundColor Red
        Write-Host "║  Kiro-CLI TOKEN 可能已用完！                     ║" -ForegroundColor Red
        Write-Host "║  请执行：kiro-cli login 切换账号                 ║" -ForegroundColor Yellow
        Write-Host "╚══════════════════════════════════════════════════╝" -ForegroundColor Red
        return $false
    }
}

# ============================================================
# 审计员 — 问题2修复：去掉死代码
# ============================================================
function Invoke-Auditor {
    param([string]$StepId, [string]$Title)

    Show-Banner -StepId $StepId -Title $Title -Role "审计员" -Tool "codebuddy (GLM 5.1)"
    Write-Log "审计员" "审计: $StepId"
    $stepDir = Get-StepDir $StepId
    $taskCardPath = Join-Path $stepDir "task-card.md"
    $selfCheckPath = Join-Path $stepDir "self-check.md"
    if (-not (Test-Path $taskCardPath) -or -not (Test-Path $selfCheckPath)) {
        Write-Log "审计员" "缺文件" "ERROR"; return "ERROR"
    }

    $taskCardEssential = Extract-TaskCardSections -TaskCardPath $taskCardPath -Sections @(3, 5)
    $selfCheckContent = Get-Content $selfCheckPath -Raw -Encoding utf8
    $quickref = Get-QuickrefContent -Role "auditor"

    # 从 self-check 第1节提取变更文件列表
    $changedFiles = @()
    if ($selfCheckContent -match "(?ms)## 1.*?(?=## 2)") {
        $section1 = $Matches[0]
        $fileMatches = [regex]::Matches($section1, "(?m)(src/[\w/]+\.py)")
        foreach ($m in $fileMatches) { $changedFiles += $m.Value }
    }
    $fileList = if ($changedFiles.Count -gt 0) {
        ($changedFiles | ForEach-Object { "- $ProjectRoot\$($_ -replace '/','\') (全文)" }) -join "`n"
    } else { "- 按 self-check 第1节列出的文件读取" }

    $prompt = @"
【审计员】验证产出是否满足任务卡，不写代码不修代码。

--- 规则 ---
$quickref

--- 任务卡（接口契约+验收标准） ---
$taskCardEssential

--- 自检报告 ---
$selfCheckContent

--- 需验证的源码文件 ---
$fileList

--- 输出 ---
写入：$stepDir\audit.md（9章节格式）
PASS后额外：更新 $DocsDir\code-map.md（仅新增/变更模块，一行一模块）
结论最后一行明确写：PASS / REJECT / CONDITIONAL_PASS
"@

    if ($DryRun) {
        Set-Content -Path (Join-Path $stepDir "auditor-prompt.md") -Value $prompt -Encoding utf8NoBOM
        Write-Log "审计员" "[DRY RUN]"; return "PASS"
    }

    $tmpFile = Join-Path $env:TEMP "audit_$(Get-Random).md"
    Set-Content -Path $tmpFile -Value $prompt -Encoding utf8NoBOM
    Write-Host "  [审计员/codebuddy] 调用中..." -NoNewline -ForegroundColor DarkCyan
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $result = Get-Content $tmpFile -Raw | codebuddy -p -y --model glm-5.1 2>&1
    $exitCode = $LASTEXITCODE
    $sw.Stop()
    $elapsed = $sw.Elapsed.ToString("mm\:ss")
    if ($exitCode -eq 0 -and $result) {
        Write-Host " 完成 (${elapsed})" -ForegroundColor Green
    } else {
        Write-Host " 失败 (${elapsed}, exit=$exitCode)" -ForegroundColor Red
    }
    Remove-Item $tmpFile -Force -ErrorAction SilentlyContinue

    # Token 用完时停止
    if ($exitCode -ne 0 -or -not $result) {
        Write-Log "审计员" "codebuddy 调用失败(exit=$exitCode)" "ERROR"
        Write-Host ""
        Write-Host "╔══════════════════════════════════════════════════╗" -ForegroundColor Red
        Write-Host "║  CodeBuddy TOKEN 可能已用完！                    ║" -ForegroundColor Red
        Write-Host "║  请执行以下步骤换账号：                          ║" -ForegroundColor Red
        Write-Host "║  1. npm uninstall -g @tencent-ai/codebuddy-code ║" -ForegroundColor Yellow
        Write-Host "║  2. 浏览器登录新账号 codebuddy.cn                ║" -ForegroundColor Yellow
        Write-Host "║  3. npm install -g @tencent-ai/codebuddy-code   ║" -ForegroundColor Yellow
        Write-Host "║  4. 重新运行编排器（自动断点续跑）               ║" -ForegroundColor Yellow
        Write-Host "╚══════════════════════════════════════════════════╝" -ForegroundColor Red
        Write-Host ""
        return "ERROR"
    }

    # 问题2修复：直接处理结果（不再套 if）
    $resultText = $result -join "`n"
    Set-Content -Path (Join-Path $stepDir "audit.md") -Value $resultText -Encoding utf8NoBOM
    $verdict = Parse-AuditVerdict -Text $resultText
    switch ($verdict) {
        "PASS"             { Write-Log "审计员" "PASS ✓" "OK"; Update-StatusFile -StepDir $stepDir -Status "done" -Role "审计员" }
        "CONDITIONAL_PASS" { Write-Log "审计员" "CONDITIONAL_PASS" "WARN"; Update-StatusFile -StepDir $stepDir -Status "done" -Role "审计员" }
        "REJECT"           { Write-Log "审计员" "REJECT ✗" "ERROR" }
        default            { Write-Log "审计员" "无法解析→REJECT" "ERROR"; $verdict = "REJECT" }
    }
    return $verdict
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

    $summary = "# 阶段 $StageNum 摘要`n`n完成时间：$(& $Timestamp)`n`n## 步骤清单`n`n"
    $archiveDirs = Get-ChildItem $stageArchive -Directory
    foreach ($dir in $archiveDirs) {
        $tcPath = Join-Path $dir.FullName "task-card.md"
        $title = $dir.Name
        if (Test-Path $tcPath) {
            $tc = Get-Content $tcPath -Raw -Encoding utf8
            if ($tc -match "# 任务卡：\S+\s+(.+)") { $title = $Matches[1] }
        }
        $summary += "- $($dir.Name): $title`n"
    }
    Set-Content -Path (Join-Path $stageArchive "summary.md") -Value $summary -Encoding utf8NoBOM
    Write-Log "归档" "阶段 $StageNum 归档完成" "OK"
}

# ============================================================
# 问题4修复：检查并归档已完成的旧阶段
# ============================================================
function Invoke-PendingArchives {
    param([string]$CurrentStageNum)
    # 扫描 tasks/ 下所有阶段，如果某阶段全部 done 且未归档则归档
    $allStepDirs = Get-ChildItem $TasksDir -Directory | Where-Object { $_.Name -match "^\d+\." }
    $stageGroups = $allStepDirs | Group-Object { ($_.Name -split '\.')[0] }
    foreach ($group in $stageGroups) {
        $stageNum = $group.Name
        if ($stageNum -ge $CurrentStageNum) { continue }
        # 检查是否已归档
        $archivePath = Join-Path $ArchiveDir "stage-$stageNum"
        if (Test-Path $archivePath) { continue }
        # 检查该阶段所有步骤是否都 done
        $allDone = $true
        foreach ($dir in $group.Group) {
            $statusFile = Join-Path $dir.FullName "status.md"
            if (-not (Test-Path $statusFile)) { $allDone = $false; break }
            $sc = Get-Content $statusFile -Raw -Encoding utf8
            if ($sc -notmatch "状态：done") { $allDone = $false; break }
        }
        if ($allDone) {
            Write-Log "归档" "检测到阶段 $stageNum 全部完成但未归档，执行归档"
            Invoke-Archive -StageNum $stageNum
        }
    }
}

# ============================================================
# 主循环：单步骤
# ============================================================
function Run-SingleStep {
    param([string]$StepId, [string]$Title)

    Write-Log "编排器" "━━━ $StepId - $Title ━━━"
    $stepDir = Get-StepDir $StepId

    # 检查是否已归档（已完成的阶段会移到 archive/）
    $stageNum = ($StepId -split '\.')[0]
    $archivePath = Join-Path $ArchiveDir "stage-$stageNum" $StepId
    if (Test-Path $archivePath) {
        Write-Log "编排器" "$StepId 已归档，跳过" "OK"
        return $true
    }

    $statusFile = Join-Path $stepDir "status.md"
    $rejectCount = 0
    $skipPlanning = $false
    $skipToAudit = $false

    if (Test-Path $statusFile) {
        $statusContent = Get-Content $statusFile -Raw -Encoding utf8
        if ($statusContent -match "状态：done") {
            Write-Log "编排器" "$StepId 已完成，跳过" "OK"
            return $true
        }
        if ($statusContent -match "REJECT 累计：(\d+)") { $rejectCount = [int]$Matches[1] }
        if ($statusContent -match "状态：auditing") {
            Write-Log "编排器" "$StepId 恢复：从审计继续"
            $skipPlanning = $true; $skipToAudit = $true
        } elseif ($statusContent -match "状态：(executing|rejected_to_executor)") {
            Write-Log "编排器" "$StepId 恢复：从执行继续"
            $skipPlanning = $true
        }
    }

    # 规划
    $taskCardPath = Join-Path $stepDir "task-card.md"
    if (-not $skipPlanning -and -not (Test-Path $taskCardPath)) {
        if (-not (Invoke-Planner -StepId $StepId -Title $Title)) {
            return $false
        }
    }

    # 执行+审计循环
    while ($rejectCount -lt $MaxReject) {
        if ($skipToAudit) {
            $skipToAudit = $false
        } else {
            if (-not (Invoke-Executor -StepId $StepId -Title $Title -AttemptNum ($rejectCount + 1))) {
                return $false
            }
        }

        $verdict = Invoke-Auditor -StepId $StepId -Title $Title
        switch ($verdict) {
            "PASS" {
                Write-Host "  ✓ PASS — 步骤通过" -ForegroundColor Green
                Update-ProgressMd -StepId $StepId -Title $Title -Role "完成" -Status "done"
                if (-not $DryRun) {
                    Push-Location $ProjectRoot
                    # 问题8修复：有变更才 commit
                    git add -A 2>&1 | Out-Null
                    $hasChanges = git diff --cached --quiet 2>&1; $diffExit = $LASTEXITCODE
                    if ($diffExit -ne 0) {
                        git commit -m "[$StepId] $Title" 2>&1 | Out-Null
                        # git tag 标记状态
                        git tag "step/$StepId/pass" 2>&1 | Out-Null
                    }
                    Pop-Location
                }
                Write-Log "编排器" "$StepId PASS ✓ (tagged: step/$StepId/pass)" "OK"
                return $true
            }
            "CONDITIONAL_PASS" {
                Write-Host "  ~ CONDITIONAL_PASS — 有条件通过" -ForegroundColor Yellow
                Update-ProgressMd -StepId $StepId -Title $Title -Role "完成" -Status "done"
                if (-not $DryRun) {
                    Push-Location $ProjectRoot
                    git add -A 2>&1 | Out-Null
                    $hasChanges = git diff --cached --quiet 2>&1; $diffExit = $LASTEXITCODE
                    if ($diffExit -ne 0) {
                        git commit -m "[$StepId] $Title (conditional)" 2>&1 | Out-Null
                        git tag "step/$StepId/conditional-pass" 2>&1 | Out-Null
                    }
                    Pop-Location
                }
                Write-Log "编排器" "$StepId CONDITIONAL_PASS (tagged: step/$StepId/conditional-pass)" "WARN"
                return $true
            }
            "REJECT" {
                $rejectCount++
                Write-Host "  ✗ REJECT ($rejectCount/$MaxReject) — 返工" -ForegroundColor Red
                Write-Log "编排器" "REJECT $rejectCount/$MaxReject" "WARN"
                Update-StatusFile -StepDir $stepDir -Status "rejected_to_executor" -Role "执行者" -RejectCount $rejectCount
                Update-ProgressMd -StepId $StepId -Title $Title -Role "执行者" -Status "rejected_to_executor" -RejectCount $rejectCount
            }
            default { Write-Log "编排器" "异常: $verdict" "ERROR"; return $false }
        }
    }

    # 熔断
    Write-Log "编排器" "熔断! $MaxReject 次REJECT" "ERROR"
    Update-StatusFile -StepDir $stepDir -Status "escalated" -Role "规划者" -RejectCount $rejectCount
    Update-ProgressMd -StepId $StepId -Title $Title -Role "规划者" -Status "escalated" -RejectCount $rejectCount
    Set-Content -Path (Join-Path $stepDir "escalation.md") -Value "# 熔断：$StepId`n`nREJECT ${rejectCount}次。需规划者重新评估。`n时间：$(& $Timestamp)" -Encoding utf8NoBOM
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
    Write-Log "编排器" "未找到 $indexFile" "ERROR"
    return @()
}

# ============================================================
# 入口
# ============================================================
if ($RunAll) {
    $steps = Get-StepsList
    if ($steps.Count -eq 0) {
        Write-Host "请先创建 $DevStepsDir\stages-index.json" -ForegroundColor Red; exit 1
    }
    Write-Log "编排器" "全量运行 ($($steps.Count) 步)"

    # 问题4修复：启动时检查待归档的旧阶段
    $firstStage = ($steps[0].id -split '\.')[0]
    Invoke-PendingArchives -CurrentStageNum $firstStage

    $ok = 0; $fail = 0; $currentStage = ""

    foreach ($step in $steps) {
        $stageNum = ($step.id -split '\.')[0]

        if ($currentStage -and $stageNum -ne $currentStage -and $ok -gt 0) {
            Invoke-Archive -StageNum $currentStage
        }
        $currentStage = $stageNum

        if (Run-SingleStep -StepId $step.id -Title $step.title) {
            $ok++
        } else {
            $fail++; Write-Log "编排器" "$($step.id) 失败，停止" "ERROR"; break
        }
    }

    if ($fail -eq 0 -and $currentStage) { Invoke-Archive -StageNum $currentStage }
    Write-Log "编排器" "完成: 成功=$ok 失败=$fail"

} elseif ($StepId) {
    Run-SingleStep -StepId $StepId -Title $StepTitle

} else {
    Write-Host @"

三角色自动化编排器 v2
=====================
用法:
  .\orchestrator.ps1 -StepId "1.1-skeleton" -StepTitle "项目骨架与配置加载"
  .\orchestrator.ps1 -RunAll
  .\orchestrator.ps1 -RunAll -DryRun
  .\orchestrator.ps1 -StepId "3.4-topk-vote" -ForceExecutor kiro

角色: 规划师=Kiro Opus4.6 | 执行者=Codex GPT5.5(主)/Kiro Sonnet4.6(辅) | 审计员=CodeBuddy GLM5.1
Tag: step/{step-id}/pass | step/{step-id}/conditional-pass

步骤索引: $DevStepsDir\stages-index.json
"@ -ForegroundColor Cyan

    $steps = Get-StepsList
    if ($steps.Count -gt 0) {
        $steps | ForEach-Object { Write-Host "  $($_.id)  $($_.title)  [复杂度:$($_.complexity)]" -ForegroundColor White }
    } else {
        Write-Host "  (未找到步骤索引文件)" -ForegroundColor Yellow
    }
}


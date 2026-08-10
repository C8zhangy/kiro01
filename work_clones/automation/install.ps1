#Requires -Version 5.1
<#
.SYNOPSIS
    安装脚本 — 将 automation 系统集成到目标项目
.DESCRIPTION
    运行此脚本会：
    1. 创建必要的目录结构（tasks/、logs/）
    2. 将 hooks 安装到 .kiro/hooks/
    3. 将 watchdog-config.json 复制到项目根
    4. 创建初始的 docs/code-map.md
    5. 创建初始的 PROGRESS.md
.USAGE
    pwsh -File ".\automation\install.ps1"
#>

$AutomationDir = $PSScriptRoot
$ProjectRoot = Split-Path $AutomationDir -Parent

Write-Host "三角色编排系统安装器" -ForegroundColor Cyan
Write-Host "项目根目录: $ProjectRoot" -ForegroundColor Gray
Write-Host ""

# 1. 创建目录
$dirs = @(
    (Join-Path $ProjectRoot "tasks"),
    (Join-Path $ProjectRoot "tasks\archive"),
    (Join-Path $AutomationDir "logs"),
    (Join-Path $ProjectRoot ".kiro"),
    (Join-Path $ProjectRoot ".kiro\hooks")
)
foreach ($d in $dirs) {
    if (-not (Test-Path $d)) {
        New-Item -ItemType Directory -Path $d -Force | Out-Null
        Write-Host "  [创建] $($d.Replace($ProjectRoot, '.'))" -ForegroundColor Green
    }
}

# 2. 安装 Hooks
$hooksSource = Join-Path $AutomationDir "hooks"
$hooksDest = Join-Path $ProjectRoot ".kiro\hooks"
if (Test-Path $hooksSource) {
    Get-ChildItem $hooksSource -Filter "*.json" | ForEach-Object {
        Copy-Item $_.FullName (Join-Path $hooksDest $_.Name) -Force
        Write-Host "  [Hook] $($_.Name) → .kiro/hooks/" -ForegroundColor Green
    }
}

# 3. 复制 watchdog-config
$wcSrc = Join-Path $AutomationDir "watchdog-config.json"
$wcDst = Join-Path $ProjectRoot "watchdog-config.json"
if ((Test-Path $wcSrc) -and -not (Test-Path $wcDst)) {
    Copy-Item $wcSrc $wcDst
    Write-Host "  [配置] watchdog-config.json → 项目根" -ForegroundColor Green
}

# 4. 创建 code-map（如不存在）
$codeMapPath = Join-Path $AutomationDir "docs\code-map.md"
if (-not (Test-Path $codeMapPath)) {
    $codeMapContent = @"
# Code Map — 模块职责表

> 由审计员在每步 PASS 后维护。记录项目所有模块的职责和接口。

## 模块职责表

| 路径 | 职责 |
|------|------|
| （审计员填写） | |
"@
    Set-Content -Path $codeMapPath -Value $codeMapContent -Encoding utf8NoBOM
    Write-Host "  [文档] automation/docs/code-map.md 已创建" -ForegroundColor Green
}

# 5. 创建 PROGRESS.md（如不存在）
$progressPath = Join-Path $ProjectRoot "PROGRESS.md"
if (-not (Test-Path $progressPath)) {
    $progressContent = @"
# 项目进度

## 当前状态

尚未开始开发。

## 当前任务

无

## 下一步

运行 ``pwsh -File .\automation\orchestrator.ps1 -RunAll`` 开始自动化开发。

## 最近更新

- （无）

=== 以下为详情区，按需读取 ===

## 整体进度

| 阶段 | 状态 |
|------|------|
| 阶段 1 | 未开始 |

## 技术债务

（无）

## 关键决策

（无）
"@
    Set-Content -Path $progressPath -Value $progressContent -Encoding utf8NoBOM
    Write-Host "  [文档] PROGRESS.md 已创建" -ForegroundColor Green
}

# 6. 创建 tasks/bugs.md（如不存在）
$bugsPath = Join-Path $ProjectRoot "tasks\bugs.md"
if (-not (Test-Path $bugsPath)) {
    $bugsContent = @"
# BUG 追踪

> 格式：## BUG-{NNN} [待修] / [已修复] / [搁置]

<!-- 在此添加 BUG 条目 -->
"@
    Set-Content -Path $bugsPath -Value $bugsContent -Encoding utf8NoBOM
    Write-Host "  [文档] tasks/bugs.md 已创建" -ForegroundColor Green
}

Write-Host ""
Write-Host "✓ 安装完成！" -ForegroundColor Green
Write-Host ""
Write-Host "下一步：" -ForegroundColor Cyan
Write-Host "  1. 编辑 automation/docs/dev-steps/stages-index.json 定义你的开发步骤" -ForegroundColor White
Write-Host "  2. 在 automation/docs/dev-steps/ 下创建对应的 stage-{N}-xxx.md 文件" -ForegroundColor White
Write-Host "  3. 运行: pwsh -File .\automation\orchestrator.ps1 -RunAll -DryRun" -ForegroundColor White
Write-Host "     先干跑一次检查 prompt 是否合理" -ForegroundColor Gray
Write-Host "  4. 确认无误后: pwsh -File .\automation\orchestrator.ps1 -RunAll" -ForegroundColor White

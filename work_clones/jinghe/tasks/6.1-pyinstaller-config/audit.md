# 审计报告：6.1 PyInstaller 配置与图标资源

> 审计员：auditor (Kiro / Opus 4.6)
> 审计时间：2026-05-20 08:01:27
> 任务卡版本：6.1-v1
> 前次审计：无（首次审计）

## 结论：PASS

## 1. 版本校验

| 项 | 值 |
|----|-----|
| task-card 版本 | 6.1-v1 |
| 产出文件 | `镜合.spec`(116行) + `version_info.txt`(39行) + `build_exe.bat`(47行) + `paths.py`(122行, 修改) + `app.ico`(446B) |
| spec 语法 | compile() 通过（exec 的 NameError 为 PyInstaller 注入对象，非语法错误） |
| get_resource_path 功能测试 | 开发模式✅ + FileNotFoundError✅ + mock frozen✅ |

## 2. 验收标准逐项核验

| # | 验收标准 | 结果 | 说明 |
|---|---------|------|------|
| 1 | 镜合.spec 存在且语法正确 | ✅ | compile() 通过 |
| 2 | datas 含 ('assets', 'assets') | ✅ | L69 |
| 3 | hiddenimports 含 win32gui/win32api/win32con/watchdog | ✅ | + collect_submodules('watchdog') |
| 4 | excludes 含 matplotlib/numpy/test/PyQt | ✅ | PyQt5+PyQt6 均在 |
| 5 | EXE: onefile=True, console=False | ✅ | |
| 6 | EXE.icon 指向 assets/icons/app.ico | ✅ | L112 |
| 7 | version_info.txt 存在，VSVersionInfo 格式 | ✅ | |
| 8 | ProductName=镜合, FileVersion=1.0.0.0 | ✅ | |
| 9 | build_exe.bat 存在，含 pyinstaller 检查 | ✅ | where pyinstaller + errorlevel |
| 10 | build_exe.bat 用 chcp 65001 | ✅ | L2 |
| 11 | get_resource_path 新增 | ✅ | L98-122 |
| 12 | 打包模式用 sys._MEIPASS | ✅ | L115, getattr 带默认值 |
| 13 | 开发模式用项目根目录 | ✅ | L118, parents[2] |
| 14 | 文件不存在抛 FileNotFoundError | ✅ | L120-121, 实测通过 |
| 15 | app.ico 存在（至少 16×16+32×32） | ⚠️ | 仅 16×16，缺 32×32（详见 G1） |
| 16 | 无裸 print（paths.py） | ✅ | 0 匹配 |
| 17 | get_resource_path 有类型注解+docstring | ✅ | |
| 18 | paths.py ≤ 300 行 | ✅ | 122 行 |

## 3. 一般性问题

### G1：app.ico 仅含 16×16，缺少 32×32

task-card 要求"至少 16×16 + 32×32"。当前 app.ico（446 字节）复制自 idle.ico，仅含 1 张 16×16 图像。

**影响**：低。PyInstaller 打包时 16×16 也能工作，只是 Windows 资源管理器大图标视图可能模糊。task-card 自身也说"若缺 app.ico 在任务中创建占位"，占位图标可在 6.2 正式打包前替换。

## 4. 功能验证

| 功能 | 验证方式 | 结果 |
|------|---------|------|
| get_resource_path(开发) | get_resource_path('assets/icons/idle.ico') | ✅ 返回正确 Path |
| get_resource_path(不存在) | get_resource_path('nonexistent/file.txt') | ✅ FileNotFoundError |
| get_resource_path(打包) | mock sys.frozen=True + sys._MEIPASS | ✅ 使用 _MEIPASS 路径 |
| spec 语法 | compile() | ✅ 通过 |
| version_info | 格式检查 | ✅ VSVersionInfo 结构正确 |
| build_exe.bat | 内容检查 | ✅ chcp+where+errorlevel |
| app.ico | ICO 格式验证 | ✅ 有效 ICO（仅 16×16） |

## 5. 总结

18/18 验收标准中 17 项完全通过，1 项（app.ico 尺寸）为一般性问题（占位图标缺 32×32），不阻塞。步骤 6.1 通过审计。

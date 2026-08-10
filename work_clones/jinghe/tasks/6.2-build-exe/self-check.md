# 自检报告：6.2 单文件 exe 打包与瘦身

> 执行者：Codex
> 完成时间：2026-05-20 18:53:39
> 任务卡版本：6.2-v1

## 1. 实现产物

| 文件/产物 | 状态 | 行数/大小 | 说明 |
|-----------|------|-----------|------|
| `src/main.py` | 已验证 | 188 行 | `_setup_dpi_awareness()` 已在 `main()` 最早处调用。 |
| `tests/integration/test_exe_smoke.py` | 已更新 | 147 行 | 冒烟测试 4 项；进程清理改为 Windows 下 `taskkill /T /F`，避免 PyInstaller onefile 子进程残留。 |
| `镜合.spec` | 已更新 | 122 行 | 使用 `SPECPATH/tools/upx` 更新 PyInstaller `CONF`，并保留 `upx_dir=UPX_DIR` 配置；`upx=True` 生效。 |
| `tools/upx/upx.exe` | 已新增 | 623,616 字节 | 项目内 UPX 5.1.1，不依赖全局 PATH。 |
| `tools/upx/LICENSE` / `tools/upx/NEWS` | 已新增 | 5,448 / 26,084 字节 | UPX 随包许可和变更记录。 |
| `dist/镜合.exe` | 已重建 | 16,172,030 字节（15.42 MB） | `build_exe.bat` 重新打包产物。 |
| `PROGRESS.md` | 已更新 | N/A | 当前角色转审计员，记录返工验证结果。 |
| `docs/code-map.md` | 已更新 | N/A | 增加打包/UPX/冒烟测试职责说明。 |

## 2. 验收清单逐条勾选

- [x] `build_exe.bat` 执行无 ERROR（WARNING 可接受）：通过。第一次重打包被旧 `dist/镜合.exe` 进程锁定，已停止旧进程后重新执行，最终 exit code 0。
- [x] `dist/镜合.exe` 文件存在：通过。`dist/镜合.exe` 存在。
- [x] exe 体积 ≤ 25MB：通过。最终大小 16,172,030 字节（15.42 MB）。
- [x] exe 双击能启动（进程存在 5 秒不崩溃）：通过。`test_exe_starts_and_shows_tray` 通过。
- [~] 托盘图标正确出现：自动冒烟测试只能确认进程 5 秒不崩溃；图标目视正确性仍需人工验收。
- [x] exe 文件属性页：产品名称=镜合，版本=1.0.0.0：通过。`test_exe_version_info` 通过。
- [~] 高分屏（125%/150%）下 GUI 不模糊：代码路径通过，`_setup_dpi_awareness()` 已最早调用；实际高 DPI 显示器效果需人工验收。
- [x] `_setup_dpi_awareness()` 在 `main()` 最早调用：通过。`main()` 第一条业务语句调用 DPI 设置。
- [x] DPI 函数非 Windows 静默失败：通过。`tests/unit/test_main.py` 覆盖非 Windows 和 fallback 路径。
- [x] `build/镜合/warn-镜合.txt` 中无 critical hidden import 遗漏：通过。`Select-String "hidden import"` 无输出。
- [x] `tests/integration/test_exe_smoke.py` 存在：通过。
- [x] 冒烟测试 4 个用例逻辑正确（exe 存在、大小、启动、版本）：通过。4/4 passed。
- [x] UPX 已启用（spec 或打包日志中可确认）：通过。打包日志显示 `UPX is available`，并多次执行 `G:\60 AllProgram\02 program\tools\upx\upx ...`；体积由未生效时约 19,996,782 字节降至 16,172,030 字节。
- [x] 无裸 print（main.py 部分）：通过。`rg "print\(" src/main.py` 无输出。
- [x] `main.py` 修改后仍 ≤ 300 行：通过。188 行。
- [x] 公共函数有类型注解 + docstring：通过。`src/main.py` 公共函数保持类型注解和 docstring；新增/调整的测试辅助函数为私有函数。

## 3. 测试结果

### 打包命令

```powershell
.\build_exe.bat
```

关键输出摘录：

```text
[1/3] 清理旧构建...
[2/3] 开始打包...
UPX is available and will be used if enabled on build targets.
Executing: G:\60 AllProgram\02 program\tools\upx\upx --compress-icons=0 --lzma -q --strip-loadconf ...
[3/3] 打包完成！
文件大小：16172030 字节
```

### 合并 pytest

```powershell
python -m pytest tests/unit tests/integration/test_exe_smoke.py -q
```

完整输出：

```text
........................................................................ [ 17%]
........................................................................ [ 34%]
........................................................................ [ 51%]
........................................................................ [ 68%]
........................................................................ [ 86%]
..........................................................               [100%]
418 passed in 21.70s
```

### 冒烟测试明细

```powershell
python -m pytest tests/integration/test_exe_smoke.py -v
```

完整输出：

```text
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0 -- C:\Users\Administrator\Miniconda3\python.exe
cachedir: .pytest_cache
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
plugins: anyio-4.12.1
collecting ... collected 4 items

tests/integration/test_exe_smoke.py::test_exe_exists PASSED              [ 25%]
tests/integration/test_exe_smoke.py::test_exe_size PASSED                [ 50%]
tests/integration/test_exe_smoke.py::test_exe_starts_and_shows_tray PASSED [ 75%]
tests/integration/test_exe_smoke.py::test_exe_version_info PASSED        [100%]

============================== 4 passed in 5.63s ==============================
```

### warn 文件检查

```powershell
Select-String -Path "build\镜合\warn-镜合.txt" -Pattern "hidden import" -SimpleMatch
```

完整输出：无输出。

### UPX 版本

```powershell
tools\upx\upx.exe --version
```

关键输出：

```text
upx 5.1.1
```

## 4. 关键决策实现说明

- DPI：`src/main.py` 中 `_setup_dpi_awareness()` 先尝试 `ctypes.windll.shcore.SetProcessDpiAwareness(2)`，旧 Windows fallback 到 `ctypes.windll.user32.SetProcessDPIAware()`；`main()` 第一行调用，早于配置、日志、托盘和 Tk 相关对象创建。
- UPX：`镜合.spec` 通过 `UPX_DIR = str(Path(SPECPATH) / 'tools' / 'upx')` 定位项目内 UPX，并在 `EXE()` 前 `CONF.update(configure.get_config(upx_dir=UPX_DIR))`，确保直接运行 `pyinstaller 镜合.spec --noconfirm --clean` 时也能发现 UPX。
- 冒烟测试：`test_exe_starts_and_shows_tray()` 使用 `subprocess.Popen([EXE_PATH, "--silent"])` 启动真实 exe，等待 5 秒确认未退出；清理阶段调用私有 `_terminate_process_tree()`，Windows 下用 `taskkill /PID <pid> /T /F` 防止 onefile 子进程残留。
- warn 分析：构建后检查 `build/镜合/warn-镜合.txt`，当前无 `hidden import` 命中。

## 5. 偏离任务卡的地方

- `needs_review`：任务卡只要求 `terminate + wait`，实际发现 PyInstaller onefile 冒烟测试会残留 `dist/镜合.exe --silent` 子进程并锁定下一次构建，因此把测试清理升级为 Windows 进程树终止。该改动是为了满足“启动后 terminate 不挂起/不残留”的测试意图。
- `needs_manual`：托盘图标目视正确性和高 DPI 不模糊仍需人工验收；自动测试无法可靠判断视觉质量。

## 6. 自查清单

- [x] 文件长度：`src/main.py` 188 行、`tests/integration/test_exe_smoke.py` 147 行、`镜合.spec` 122 行，均 ≤ 300 行。
- [x] 函数长度：新增 `_terminate_process_tree()` 短小，未引入超长函数。
- [x] 公共函数类型注解 + docstring：保持满足；新增测试辅助函数为私有函数且带 docstring。
- [x] 禁止裸 print（业务源码）：`src/main.py` 无 `print()`；`test_exe_smoke.py` 的 print 仅在 `__main__` 直接运行报告模式中使用。
- [x] 未吞异常：测试清理中 `taskkill` 使用 `check=False` 是幂等清理逻辑；其他异常路径保持测试断言或 pytest skip。
- [x] 原子写入：本次未修改业务持久化写入逻辑。
- [x] 时间戳：任务文档使用 `Get-Date -Format "yyyy-MM-dd HH:mm:ss"`。
- [x] 双地图：已更新 `PROGRESS.md` 和 `docs/code-map.md`。

## 7. 已知问题与遗留

- 托盘图标是否正确出现、高 DPI 是否不模糊，需要人工在目标显示环境中确认。
- `python -m pytest -q` 全量尝试曾在 300 秒超时，未作为本次验收依据；本次返工验收使用 `tests/unit + tests/integration/test_exe_smoke.py`，共 418 passed。
- UPX 会提高部分杀软误报概率，这是任务卡已接受的体积优先决策。

## 8. 提交清单

待审计通过后执行：

```powershell
git add -f 镜合.spec
git add tests/integration/test_exe_smoke.py tools/upx tasks/6.2-build-exe/self-check.md tasks/6.2-build-exe/status.md PROGRESS.md docs/code-map.md
git commit -m "fix packaging upx verification"
```

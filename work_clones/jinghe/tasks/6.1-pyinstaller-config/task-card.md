# 任务卡：6.1 PyInstaller 配置与图标资源

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-20 07:43:50
> 任务卡版本：6.1-v1
> 对应开发步骤：docs/dev-steps/06-stage6-packaging.md 步骤 6.1

## 1. 任务范围

做：
- 新增 `镜合.spec`（PyInstaller 配置）
- 新增 `version_info.txt`（exe 属性版本信息）
- 新增 `build_exe.bat`（一键打包脚本）
- 修改 `src/utils/paths.py` 新增 `get_resource_path(relative)` 函数
- 验证 `assets/icons/` 和 `assets/anim/` 已有必要资源文件

不做：
- 不执行实际打包（6.2 覆盖）
- 不制作 app.ico（assets/icons/ 已有状态图标，若缺 app.ico 在任务中创建占位）
- 不修改其他 src/ 代码

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 1.2 | `src/utils/paths.py` 已存在 |
| 全项目 | `src/main.py` 为入口 |

## 3. 接口契约

### src/utils/paths.py 新增

```python
def get_resource_path(relative: str) -> Path:
    """获取打包后/开发时的资源文件路径。

    PyInstaller --onefile 模式下资源在 sys._MEIPASS 临时目录中。
    开发模式下在项目根目录。

    Args: relative: 相对路径（如 'assets/icons/idle.ico'）。
    Returns: 资源文件的绝对 Path。
    Raises: FileNotFoundError: 资源文件不存在时。
    """
```

### 镜合.spec 结构

```python
# 关键配置项：
# - Analysis.datas: [('assets', 'assets')]
# - Analysis.hiddenimports: pywin32 子模块 + watchdog + PIL + tomli_w
# - Analysis.excludes: matplotlib/numpy/test/PyQt 等
# - EXE: onefile=True, console=False, upx=True, icon='assets/icons/app.ico'
```

### build_exe.bat

```batch
@echo off
chcp 65001
:: 清理 → pyinstaller 镜合.spec --noconfirm --clean → 输出体积
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 打包模式 | --onefile | 用户体验：双击即用 | 启动慢 1-3 秒（解压到 TEMP） |
| console | False | 无控制台窗口 | 调试时加 --console 临时开启 |
| UPX | 启用 | 体积减 30-40% | 杀软可能误报；upx_exclude 排除关键 DLL |
| 资源访问 | sys._MEIPASS | onefile 标准做法 | W5：必须用 getattr(sys, '_MEIPASS', ...) |
| hiddenimports | 显式列出 | watchdog/pywin32 子模块容易遗漏 | collect_submodules('watchdog') |
| excludes | 大包排除 | 减小体积 | 不能排除实际用到的 |
| 版本信息 | version_info.txt | exe 属性页展示 | 格式必须严格遵循 VSVersionInfo |

## 4.1 易错点详解

### W5：PyInstaller _MEIPASS 路径

```python
import sys
from pathlib import Path


def get_resource_path(relative: str) -> Path:
    """获取资源文件路径（兼容打包和开发模式）。"""
    if getattr(sys, "frozen", False):
        # PyInstaller --onefile 解压临时目录
        base = Path(getattr(sys, "_MEIPASS"))
    else:
        # 开发模式：项目根目录（paths.py 在 src/utils/ 下，parents[2] 是根）
        base = Path(__file__).resolve().parents[2]
    result = base / relative
    if not result.exists():
        raise FileNotFoundError(f"资源文件不存在：{result}")
    return result
```

关键点：
- `sys.frozen` 和 `sys._MEIPASS` 只在打包后存在
- 用 `getattr` 带默认值，不要直接 `sys._MEIPASS`（开发时不存在）
- 开发模式下 `parents[2]` 从 `src/utils/paths.py` 向上两级到项目根
- 必须校验文件存在性（资源漏打包时立即报错）

### G1：build_exe.bat 错误处理

```batch
@echo off
chcp 65001 >nul
echo === 镜合 打包脚本 ===
echo.

:: 检查 pyinstaller 是否可用
where pyinstaller >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 pyinstaller，请先安装：pip install pyinstaller
    exit /b 1
)

echo [1/3] 清理旧构建...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [2/3] 开始打包...
pyinstaller 镜合.spec --noconfirm --clean
if errorlevel 1 (
    echo [错误] 打包失败，请查看上方日志
    exit /b 1
)

echo [3/3] 打包完成！
echo.
for %%F in (dist\镜合.exe) do echo 输出：%%~fF (%%~zF 字节)
```

关键点：
- 先检查 pyinstaller 是否安装
- 每步检查 errorlevel
- 最后输出文件路径和大小

### W1：hiddenimports 完整列表

```python
hiddenimports = [
    # pywin32
    'win32timezone', 'win32gui', 'win32con', 'win32api', 'win32file',
    'pywintypes', 'pythoncom',
    # PIL/tkinter 集成
    'PIL._tkinter_finder',
    # TOML
    'tomli_w',
    # send2trash
    'send2trash',
] + collect_submodules('watchdog')
```

关键点：
- pywin32 需要显式列出每个子模块
- `win32timezone` 容易遗漏但开机自启会用
- `collect_submodules('watchdog')` 确保 watchdog 所有 handler 被包含

## 5. 验收标准

- [ ] `镜合.spec` 存在且 Python 语法正确（`python -c "exec(open('镜合.spec').read())"` 不报错）
- [ ] spec 中 Analysis.datas 包含 `('assets', 'assets')`
- [ ] spec 中 hiddenimports 包含 win32gui/win32api/win32con/watchdog
- [ ] spec 中 excludes 包含 matplotlib/numpy/test/PyQt
- [ ] spec 中 EXE: onefile=True, console=False
- [ ] spec 中 EXE.icon 指向 `assets/icons/app.ico`
- [ ] `version_info.txt` 存在，格式正确（VSVersionInfo 结构）
- [ ] version_info 中 ProductName = '镜合'，FileVersion = '1.0.0.0'
- [ ] `build_exe.bat` 存在，含 pyinstaller 可用性检查
- [ ] build_exe.bat 用 `chcp 65001` 处理中文
- [ ] `src/utils/paths.py` 新增 `get_resource_path(relative)` 函数
- [ ] get_resource_path: 打包模式用 `sys._MEIPASS`
- [ ] get_resource_path: 开发模式用项目根目录
- [ ] get_resource_path: 文件不存在时抛 FileNotFoundError
- [ ] `assets/icons/app.ico` 存在（至少 16×16 + 32×32）
- [ ] 无裸 print（paths.py 部分）
- [ ] get_resource_path 有类型注解 + docstring
- [ ] paths.py 修改后仍 ≤ 300 行

## 6. 测试要点

- get_resource_path: 开发模式 + 存在的文件 → 返回正确 Path
- get_resource_path: 开发模式 + 不存在的文件 → FileNotFoundError
- get_resource_path: mock sys.frozen=True + sys._MEIPASS → 用 _MEIPASS 路径
- spec 语法: `python -c "exec(open('镜合.spec').read())"` 不报错
- bat: 文件存在且可读（编码 UTF-8 with BOM 或 ANSI）
- version_info.txt: 语法正确

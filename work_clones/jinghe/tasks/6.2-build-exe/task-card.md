# 任务卡：6.2 单文件 exe 打包与瘦身

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-20 08:03:40
> 任务卡版本：6.2-v1
> 对应开发步骤：docs/dev-steps/06-stage6-packaging.md 步骤 6.2

## 1. 任务范围

做：
- 执行 `build_exe.bat`（6.1 已创建），确保打包流程无 ERROR
- 检查并修复 hiddenimport 缺失（warn 文件分析）
- 安装 UPX 并启用压缩，确保体积 ≤ 25MB
- 修改 `src/main.py`：启动时调用 `SetProcessDpiAwareness(2)` 解决高分屏模糊
- 新增 `tests/integration/test_exe_smoke.py`（打包后冒烟验证脚本）
- 记录最终 exe 体积和启动时间

不做：
- 不做干净环境验证（6.3 覆盖）
- 不修改 spec 的 Analysis 结构（6.1 已定好）
- 不签名 exe（暂无证书）

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 6.1 | `镜合.spec` + `build_exe.bat` + `version_info.txt` 已就绪 |
| 6.1 | `get_resource_path()` 已实现 |

## 3. 接口契约

### src/main.py 新增（启动最早处）

```python
def _setup_dpi_awareness() -> None:
    """设置 DPI 感知，避免高分屏模糊。

    必须在任何 GUI 操作前调用。仅 Windows 生效。
    """
```

### tests/integration/test_exe_smoke.py

```python
"""打包后 exe 冒烟验证。

使用方式：打包完成后手动运行
  python tests/integration/test_exe_smoke.py

验证：
- exe 文件存在且大小合理
- 启动 exe → 等待 5 秒 → 检查进程存在 → kill
- exe 属性中版本信息正确
"""

def test_exe_exists(): ...
def test_exe_size(): ...
def test_exe_starts_and_shows_tray(): ...
def test_exe_version_info(): ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| UPX 安装 | 下载到项目 tools/upx/ | 不污染全局 PATH | spec 中加 upx_dir 参数 |
| DPI 设置 | SetProcessDpiAwareness(2) | Per-Monitor V2，最佳缩放 | 必须在 tkinter 初始化前调用 |
| warn 文件 | 打包后检查 build/镜合/warn-镜合.txt | 发现遗漏的 hiddenimport | 有 WARNING 不一定要修（有些是误报） |
| 体积上限 | 25MB | dev-steps 规定 | UPX 压缩后应 15-20MB |
| 冒烟测试 | subprocess 启动 exe → check tray → kill | 不依赖 import，测真实打包结果 | timeout 防止挂起 |
| 杀软误报 | 文档说明，不取消 UPX | 体积优先 | 在 README 中注明 |

## 4.1 易错点详解

### W5：DPI 感知必须最早调用

```python
import sys

def _setup_dpi_awareness() -> None:
    """设置进程 DPI 感知级别。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        # PROCESS_PER_MONITOR_DPI_AWARE_V2 = 2
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        # Win7 无此 API，静默失败
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass
```

关键点：
- 必须在 `tkinter.Tk()` 创建前调用
- Win7 fallback 到 `SetProcessDPIAware()`
- 异常静默失败（不影响主功能）

### G1：冒烟测试的进程管理

```python
import subprocess
import time

def test_exe_starts_and_shows_tray():
    """启动 exe 验证不崩溃。"""
    exe_path = Path("dist/镜合.exe")
    proc = subprocess.Popen([str(exe_path), "--silent"])
    try:
        time.sleep(5)
        assert proc.poll() is None, "进程已退出，可能崩溃"
    finally:
        proc.terminate()
        proc.wait(timeout=5)
```

关键点：
- `--silent` 避免控制台输出
- try/finally 确保 terminate
- `proc.poll() is None` 表示仍在运行
- `wait(timeout=5)` 防止 terminate 后挂起

### W5：检查 warn 文件

```python
def check_warnings():
    """分析打包警告文件，输出疑似遗漏的 import。"""
    warn_file = Path("build/镜合/warn-镜合.txt")
    if not warn_file.exists():
        return
    lines = warn_file.read_text(encoding="utf-8").splitlines()
    critical = [l for l in lines if "hidden import" in l.lower()]
    if critical:
        print(f"⚠️ 发现 {len(critical)} 条 hidden import 警告：")
        for l in critical[:10]:
            print(f"  {l}")
```

## 5. 验收标准

- [ ] `build_exe.bat` 执行无 ERROR（WARNING 可接受）
- [ ] `dist/镜合.exe` 文件存在
- [ ] exe 体积 ≤ 25MB
- [ ] exe 双击能启动（进程存在 5 秒不崩溃）
- [ ] 托盘图标正确出现
- [ ] exe 文件属性页：产品名称=镜合，版本=1.0.0.0
- [ ] 高分屏（125%/150%）下 GUI 不模糊
- [ ] `_setup_dpi_awareness()` 在 main() 最早调用
- [ ] DPI 函数非 Windows 静默失败
- [ ] `build/镜合/warn-镜合.txt` 中无 critical hidden import 遗漏
- [ ] tests/integration/test_exe_smoke.py 存在
- [ ] 冒烟测试 4 个用例逻辑正确（exe 存在、大小、启动、版本）
- [ ] UPX 已启用（spec 或打包日志中可确认）
- [ ] 无裸 print（main.py 部分）
- [ ] main.py 修改后仍 ≤ 300 行
- [ ] 公共函数有类型注解 + docstring

## 6. 测试要点

- _setup_dpi_awareness: mock ctypes → 调用了 SetProcessDpiAwareness(2)
- _setup_dpi_awareness: 非 Windows → 不报错
- _setup_dpi_awareness: API 不存在 → fallback 到 SetProcessDPIAware
- exe_smoke: dist/镜合.exe 存在
- exe_smoke: 文件大小 < 25*1024*1024
- exe_smoke: subprocess 启动 → poll() is None after 5s
- exe_smoke: 启动后 terminate 不挂起
- warn 分析: 无 critical hidden import（或已在 spec 中补全）

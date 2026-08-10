# 任务卡：4.1 开机自启（注册表）

> 规划者：planner-window (Kiro)
> 创建时间：2026-05-19 20:59:47
> 任务卡版本：4.1-v1
> 对应开发步骤：docs/dev-steps/04-stage4-system.md 步骤 4.1

## 1. 任务范围

做：
- 新增 `src/startup.py`，实现注册表开机自启的 5 个函数
- 新增 `tests/unit/test_startup.py` 单元测试

不做：
- 不集成到托盘菜单（后续步骤）
- 不修改 main.py（`--silent` 已支持）
- 不做 GUI 切换开关

## 2. 依赖检查

| 步骤 | 接口 | 确认 |
|------|------|------|
| 1.5 | `main.py: parse_args()` 已支持 `--silent` 参数 | ✅ 已确认源码 |

## 3. 接口契约

```python
"""开机自启管理模块（注册表 HKCU\\Run）。"""

from __future__ import annotations

import sys
import winreg
from pathlib import Path

from src.logger import get_app_logger

APP_NAME: str = "镜合"
REG_PATH: str = r"Software\Microsoft\Windows\CurrentVersion\Run"


def is_enabled() -> bool:
    """读注册表判断是否已设置开机自启。

    Returns: True 表示注册表中存在自启项。
    Raises: OSError: 注册表访问被系统拒绝时。
    """


def enable(exe_path: Path | None = None) -> bool:
    """写入注册表实现开机自启。

    Args: exe_path: 可执行文件路径，None 时自动检测。
    Returns: True 写入成功，False 开发模式跳过。
    Raises: OSError: 注册表写入被拒绝时。
    """


def disable() -> bool:
    """从注册表删除自启项。

    Returns: True 删除成功，False 项不存在。
    Raises: OSError: 注册表操作被拒绝时。
    """


def get_current_exe_path() -> Path:
    """获取当前程序的真实可执行文件路径。

    Returns: PyInstaller 打包后为 exe 路径，开发模式为 python.exe 路径。
    """


def is_frozen() -> bool:
    """判断当前是否为 PyInstaller 打包环境。

    Returns: True 表示打包环境。
    """


def is_path_outdated() -> bool:
    """判断注册表中记录的路径是否与当前 exe 路径不一致。

    Returns: True 表示路径已过期（用户移动了 exe）。
    Raises: OSError: 注册表访问被拒绝时。
    """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 注册表路径 | HKCU（非 HKLM） | 不需管理员权限 | W4：不要用 HKEY_LOCAL_MACHINE |
| 值格式 | `"exe_path" --silent` | 含空格路径必须引号包围 | W4：路径两端加 `"..."` |
| 开发模式保护 | `is_frozen()` 为 False 时 enable 返回 False 不写入 | 避免污染开发机注册表 | — |
| 注册表句柄 | with 语句自动关闭 | 避免泄露 | W4：必须 CloseKey，用 with 更安全 |
| 路径检测 | `sys.executable`（frozen）或跳过 | PyInstaller 设置 `sys.frozen` | W5：`getattr(sys, 'frozen', False)` |
| 异常处理 | catch OSError 记日志，不吞异常 | 杀毒拦截时用户可感知 | G1：不能裸 except |

## 4.1 易错点详解

### G1：异常处理 — 注册表操作

```python
def enable(exe_path: Path | None = None) -> bool:
    if not is_frozen():
        logger.info("开发模式，跳过写入注册表")
        return False
    path = exe_path or get_current_exe_path()
    cmd = f'"{path}" --silent'
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
    except OSError as e:
        logger.exception("写入自启注册表失败：%s", e)
        raise
    logger.info("已启用开机自启：%s", cmd)
    return True
```

关键点：
- `except OSError`（不是裸 except）
- 失败时 `logger.exception` 后 raise，不吞
- with 语句确保 key 关闭

### G3：资源生命周期 — winreg key

```python
# ✅ 正确：with 语句自动关闭
with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
    winreg.QueryValueEx(key, APP_NAME)

# ❌ 错误：手动 open 忘记 close
key = winreg.OpenKey(...)
# ... 中间异常 → key 泄露
```

关键点：
- 所有 winreg.OpenKey 必须用 with
- 不要手动管理 key 生命周期

### G4：路径处理 — exe 路径

```python
def get_current_exe_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return Path(sys.executable).resolve()
```

关键点：
- 返回 `Path` 类型（函数签名约束）
- `.resolve()` 消除相对路径和符号链接
- 写入注册表时用 `str(path)` 并包 `"`

### W4：winreg 专项

```python
def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except FileNotFoundError:
        return False
    except OSError as e:
        logger.exception("读取注册表失败：%s", e)
        raise
```

关键点：
- `FileNotFoundError` 是 `OSError` 子类，必须先 catch
- 项不存在时 QueryValueEx 抛 FileNotFoundError（不是 KeyError）
- 只有 FileNotFoundError 是"正常情况"（未设置），其他 OSError 要抛出

### W5：PyInstaller 打包检测

```python
def is_frozen() -> bool:
    return getattr(sys, "frozen", False)
```

关键点：
- `sys.frozen` 只在 PyInstaller 打包后存在
- 用 `getattr` 带默认值，不要 `hasattr` + 取值

## 5. 验收标准

- [ ] `src/startup.py` 存在，包含 5 个公共函数 + 1 个常量
- [ ] `is_enabled()` 未设置时返回 False
- [ ] `enable()` 写入后注册表值为 `"<path>" --silent`
- [ ] `enable()` 写入的路径两端有双引号
- [ ] `disable()` 后 `is_enabled()` 返回 False
- [ ] `disable()` 项不存在时返回 False 不报错
- [ ] `is_path_outdated()` 路径一致返回 False
- [ ] `is_path_outdated()` 路径不一致返回 True
- [ ] `is_path_outdated()` 未设置自启时返回 False
- [ ] `is_frozen()` 开发模式返回 False
- [ ] `enable()` 开发模式（非 frozen）返回 False 不写注册表
- [ ] `get_current_exe_path()` 返回 Path 类型且为绝对路径
- [ ] 所有函数有类型注解 + docstring
- [ ] 所有 winreg.OpenKey 用 with 语句
- [ ] 异常处理：OSError 记日志后 raise，FileNotFoundError 作正常分支
- [ ] 无裸 print，日志走 `get_app_logger`
- [ ] 文件 ≤ 300 行，函数 ≤ 50 行
- [ ] pytest tests/unit/test_startup.py -v 全绿

## 6. 测试要点

- is_enabled: 注册表无项 → False
- is_enabled: 注册表有项 → True
- enable: frozen=True → 写入成功返回 True
- enable: frozen=False → 返回 False 不写入
- enable: 指定 exe_path → 值包含该路径
- enable: 路径含空格 → 值中路径被双引号包围
- enable: 路径含中文 → 正常写入（REG_SZ 支持 Unicode）
- disable: 有项 → 删除返回 True
- disable: 无项 → 返回 False 不报错
- is_path_outdated: 路径一致 → False
- is_path_outdated: 路径不一致 → True
- is_path_outdated: 未设自启 → False
- get_current_exe_path: 返回绝对 Path

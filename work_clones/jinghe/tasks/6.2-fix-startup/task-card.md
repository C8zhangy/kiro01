# 任务卡：6.2-fix 启动集成 + 单实例互斥

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-20 08:16:10
> 任务卡版本：6.2-fix-v1
> 类型：紧急修复（非原 dev-steps 步骤，打包后发现的集成遗漏）

## 1. 任务范围

做：
- 修改 `src/main.py`：`main()` 中初始化完成后启动 TrayApp.run()（阻塞主线程）
- 新增 `src/single_instance.py`：Windows Mutex 单实例锁
- 修改 `src/main.py`：启动最早处获取 Mutex，获取失败则弹窗提示"镜合已在运行"后退出

不做：
- 不改 TrayApp / SyncManager 接口
- 不改 spec 配置
- 不改现有测试（新增测试）

## 2. 依赖检查

| 模块 | 接口 |
|------|------|
| src/gui/tray_app.py | `TrayApp(manager, config, icon_dir, on_double_click).run()` — 阻塞主线程 |
| src/manager.py | `SyncManager(config, state).start()` |
| src/state.py | `SyncState(path).load()` |
| src/utils/paths.py | `get_resource_path("assets/icons")` |

## 3. 接口契约

### src/single_instance.py

```python
"""Windows 单实例互斥锁。"""

from __future__ import annotations

import sys
from typing import Optional

from src.logger import get_app_logger

MUTEX_NAME: str = "Global\\镜合_SingleInstance"


class SingleInstance:
    """使用 Windows 命名 Mutex 确保只有一个实例运行。

    Args:
        mutex_name: Mutex 名称（默认 MUTEX_NAME）。
    """

    def __init__(self, mutex_name: str = MUTEX_NAME) -> None: ...

    def acquire(self) -> bool:
        """尝试获取 Mutex。

        Returns: True 获取成功（首个实例），False 已有实例运行。
        """

    def release(self) -> None:
        """释放 Mutex。程序退出时调用。"""

    @property
    def is_running(self) -> bool:
        """是否已有另一个实例在运行。

        Returns: True 表示自己是后来者（获取失败）。
        """
```

### src/main.py 修改后的 main() 流程

```python
def main(argv=None) -> int:
    _setup_dpi_awareness()

    # 1. 单实例检查
    instance = SingleInstance()
    if not instance.acquire():
        _show_already_running_message()
        return 0

    try:
        # 2. 初始化
        args = parse_args(argv)
        config = init_app(args)
        atexit.register(shutdown, config)
        signal.signal(signal.SIGINT, _handle_sigint)

        # 3. 启动同步管理器
        state = SyncState(get_state_path())
        state.load()
        manager = SyncManager(config, state)
        manager.start()
        manager.recover()

        # 4. 启动 TrayApp（阻塞主线程直到退出）
        icon_dir = get_resource_path("assets/icons")
        app = TrayApp(manager, config, icon_dir)
        app.run()

        # 5. 正常退出
        manager.shutdown()
        return 0
    except SystemExit:
        raise
    except Exception:
        _write_crash_log(_safe_crash_log_dir())
        return 1
    finally:
        instance.release()
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 互斥方式 | Windows 命名 Mutex（`CreateMutexW`） | 进程级别、跨用户、操作系统原生 | 名称加 `Global\\` 前缀跨会话 |
| 获取失败行为 | `ctypes.windll.kernel32.GetLastError() == 183` (ERROR_ALREADY_EXISTS) | 标准判定方式 | 不要用 try/except |
| 提示方式 | `ctypes.windll.user32.MessageBoxW` | 不依赖 tkinter（最轻量） | 只弹简单提示 |
| TrayApp.run() 位置 | main 最后（阻塞） | 消息循环必须在主线程 | run 结束即程序退出 |
| manager 生命周期 | main 中 start → run 阻塞 → shutdown | 与 TrayApp 同步退出 | shutdown 放 finally 更安全 |
| 非 Windows 平台 | acquire 直接返回 True（不做限制） | 本项目仅 Windows | — |

## 4.1 易错点详解

### W1：Windows Mutex（ctypes）

```python
import ctypes
import sys

ERROR_ALREADY_EXISTS = 183

class SingleInstance:
    def __init__(self, mutex_name: str = MUTEX_NAME):
        self._mutex_name = mutex_name
        self._handle = None
        self._is_first = True
        self._log = get_app_logger(__name__)

    def acquire(self) -> bool:
        if sys.platform != "win32":
            return True  # 非 Windows 不限制
        self._handle = ctypes.windll.kernel32.CreateMutexW(
            None,   # lpMutexAttributes
            False,  # bInitialOwner
            self._mutex_name,
        )
        last_error = ctypes.windll.kernel32.GetLastError()
        if last_error == ERROR_ALREADY_EXISTS:
            self._is_first = False
            self._log.info("检测到已有实例运行（Mutex 已存在）")
            return False
        self._is_first = True
        self._log.info("单实例锁获取成功")
        return True

    def release(self) -> None:
        if self._handle is not None:
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None

    @property
    def is_running(self) -> bool:
        return not self._is_first
```

关键点：
- `CreateMutexW`（不是 `CreateMutexA`）支持 Unicode 名称
- `GetLastError() == 183` 表示 Mutex 已存在
- handle 为 None 时 release 是空操作（幂等）
- `Global\\` 前缀确保跨终端会话可见

### G1：弹窗提示（不依赖 tkinter）

```python
def _show_already_running_message() -> None:
    """使用 Win32 MessageBox 提示用户。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.user32.MessageBoxW(
            0,                    # hWnd (None = 桌面)
            "镜合已在运行中，请勿重复启动。\n如需退出，请右键托盘图标 → 退出。",
            "镜合",              # lpCaption
            0x00000040,          # MB_ICONINFORMATION
        )
    except Exception:
        pass  # 弹窗失败不影响退出
```

关键点：
- `MessageBoxW` 支持中文
- `0x40` = MB_ICONINFORMATION（蓝色 i 图标）
- 异常静默（极端情况下弹窗失败不应崩溃）

### G3：资源生命周期 — manager shutdown

```python
# main 中确保 manager 正确关闭
try:
    manager.start()
    manager.recover()
    app = TrayApp(manager, config, icon_dir)
    app.run()  # 阻塞直到用户退出
finally:
    manager.shutdown(timeout=5.0)
    instance.release()
```

关键点：
- shutdown 在 finally 中确保异常退出也能清理
- timeout 防止死等
- instance.release 最后释放

## 5. 验收标准

- [ ] `src/single_instance.py` 存在，含 SingleInstance 类
- [ ] SingleInstance.acquire() 首次调用返回 True
- [ ] SingleInstance.acquire() 第二个进程调用返回 False
- [ ] SingleInstance.release() 释放 Mutex（CloseHandle）
- [ ] SingleInstance.release() 幂等（多次调用不报错）
- [ ] SingleInstance 非 Windows 时 acquire 直接返回 True
- [ ] main() 启动时获取 Mutex
- [ ] 获取失败时弹 MessageBox 提示"已在运行"
- [ ] 弹窗后 main() 返回 0 不崩溃
- [ ] main() 初始化后启动 SyncManager.start() + recover()
- [ ] main() 启动 TrayApp.run()（阻塞主线程）
- [ ] TrayApp 退出后 main() 调用 manager.shutdown()
- [ ] main() finally 中释放 SingleInstance
- [ ] _show_already_running_message 使用 MessageBoxW（不依赖 tkinter）
- [ ] 程序双击后托盘图标正确出现
- [ ] 再次双击 exe → 弹窗提示已运行 → 新进程退出
- [ ] 原进程不受第二次启动影响
- [ ] 无裸 print
- [ ] 公共函数有类型注解 + docstring
- [ ] single_instance.py ≤ 300 行，函数 ≤ 50 行
- [ ] main.py 修改后仍 ≤ 300 行
- [ ] pytest 相关单元测试全绿

## 6. 测试要点

- SingleInstance.acquire: mock CreateMutexW + GetLastError=0 → True
- SingleInstance.acquire: mock GetLastError=183 → False
- SingleInstance.release: mock CloseHandle 被调用
- SingleInstance.release: handle=None → 不调用 CloseHandle
- SingleInstance: 非 Windows → acquire 返回 True
- _show_already_running_message: mock MessageBoxW → 被调用
- main: mock SingleInstance.acquire=False → 返回 0 不进入初始化
- main: mock TrayApp.run → 确认 manager.start + recover + run 调用顺序

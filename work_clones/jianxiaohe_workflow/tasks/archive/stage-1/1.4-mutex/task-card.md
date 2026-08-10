# 任务卡：1.4-mutex 单例Mutex与文件占用检测
> 规划者：kiro-opus-4.6 | 时间：2026-05-23 23:15:20 | 版本：1.4-mutex-v1
> 对应：docs/dev-steps 步骤 1.4

---

## 1. 任务范围

**做什么**：
- `src/bootstrap/mutex_guard.py`：Windows 命名 Mutex 实现单例互斥，第二进程弹中文 MessageBoxW 后退出
- `src/bootstrap/file_lock_probe.py`：pywin32 句柄检测文件是否被占用
- 磁盘空间校验函数：写入前检查剩余空间 ≥ 源文件大小 × 3

**不做什么**：
- 不涉及 UI 框架集成（仅 Win32 原生 MessageBoxW）
- 不处理网络锁或跨机器互斥
- 不实现文件占用的自动重试/解锁逻辑

---

## 2. 依赖检查

| 依赖步骤 | 需要的接口 | 用途 |
|----------|-----------|------|
| 1.1 config_loader | `load_config() -> AppConfig` | 获取数据目录路径用于磁盘空间检查 |
| 1.2 logging_center | `get_logger(name: str) -> Logger` | 记录 Mutex 获取/释放、文件占用检测日志 |

---

## 3. 接口契约

```python
# src/bootstrap/mutex_guard.py

import ctypes
from typing import NoReturn

MUTEX_NAME: str = "Global\\JianXiaoHe_SingleInstance"

class MutexGuard:
    """Windows 命名 Mutex 单例守卫。上下文管理器协议。"""

    def __init__(self) -> None: ...
    def acquire(self) -> bool:
        """尝试获取 Mutex。成功返回 True，已有实例返回 False。"""
        ...
    def release(self) -> None:
        """释放 Mutex 句柄。"""
        ...
    def __enter__(self) -> "MutexGuard": ...
    def __exit__(self, *exc) -> None: ...


def show_duplicate_warning() -> NoReturn:
    """弹出中文 MessageBoxW 提示已有实例运行，随后 sys.exit(1)。"""
    ...


def ensure_single_instance() -> MutexGuard:
    """入口调用：获取 Mutex 或弹窗退出。返回 guard 供主流程持有。"""
    ...
```

```python
# src/bootstrap/file_lock_probe.py

from pathlib import Path

def is_file_locked(path: Path) -> bool:
    """
    检测文件是否被其他进程占用（Windows 独占锁检测）。
    不存在的文件返回 False。
    """
    ...


def check_disk_space(target_dir: Path, required_bytes: int) -> None:
    """
    检查 target_dir 所在磁盘剩余空间是否 >= required_bytes。
    不足时抛出 InsufficientDiskSpaceError。
    """
    ...


class InsufficientDiskSpaceError(OSError):
    """磁盘空间不足异常，携带 available/required 字段。"""
    available: int
    required: int
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| Mutex 创建方式 | ctypes + kernel32.CreateMutexW | 无需 pywin32 依赖，stdlib 即可 | 必须用 `Global\\` 前缀覆盖多会话 |
| 重复实例判定 | GetLastError() == ERROR_ALREADY_EXISTS | Windows 标准模式 | 必须在 CreateMutex 后立即检查 |
| 弹窗 API | ctypes user32.MessageBoxW | 无需 GUI 框架，模态阻塞 | 需传 MB_ICONWARNING + MB_SYSTEMMODAL |
| 文件占用检测 | CreateFileW 以独占模式尝试打开 | 比 pywin32 OpenFile 更可靠 | 打开后必须立即关闭句柄 |
| 磁盘空间检查 | shutil.disk_usage() | stdlib，跨盘符准确 | 需传目录而非文件路径 |
| guard 生命周期 | 主进程持有引用至退出 | 防止 GC 释放句柄导致 Mutex 丢失 | 不可存为局部变量 |

---

## 5. 验收标准

- [ ] `ensure_single_instance()` 首次调用成功返回 MutexGuard
- [ ] 同时启动第二个进程，弹出中文 MessageBoxW（含"程序已在运行"提示），点确定后进程退出码为 1
- [ ] MutexGuard 支持上下文管理器，`__exit__` 后 Mutex 释放
- [ ] `is_file_locked()` 对被 Excel 打开的 .xlsx 文件返回 True
- [ ] `is_file_locked()` 对未占用文件返回 False
- [ ] `is_file_locked()` 对不存在的路径返回 False
- [ ] `check_disk_space()` 空间充足时无异常
- [ ] `check_disk_space()` 空间不足时抛出 `InsufficientDiskSpaceError`，message 含可读的 GB 数值
- [ ] 异常对象携带 `available` 和 `required` 字段（单位 bytes）
- [ ] 所有公开函数有类型注解
- [ ] 关键路径有日志输出（DEBUG: 获取 Mutex / WARNING: 文件被占用）

---

## 6. 测试要点

- 单进程获取 Mutex 成功，release 后可再次获取
- 双进程并发启动，后者收到 ERROR_ALREADY_EXISTS
- MessageBoxW 弹窗文本为中文，含应用名称
- 用临时文件模拟独占锁，验证 is_file_locked 返回 True
- 释放锁后 is_file_locked 返回 False
- 虚拟磁盘空间不足场景下 check_disk_space 抛出正确异常
- required_bytes=0 时不抛异常
- target_dir 不存在时抛 FileNotFoundError（非 InsufficientDiskSpaceError）

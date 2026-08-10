# 任务卡：5.1 IO 优先级与并发控制

> 规划者：planner-window (Kiro)
> 创建时间：2026-05-19 22:35:39
> 任务卡版本：5.1-v1
> 对应开发步骤：docs/dev-steps/05-stage5-robustness.md 步骤 5.1

## 1. 任务范围

做：
- 新增 `src/utils/system.py`（IO 优先级 API + 慢盘检测）
- 修改 `src/manager.py` / `src/manager_runtime.py`：调度循环包入低优先级上下文 + 自适应并发
- 新增 `tests/unit/test_system.py`

不做：
- 不降低 CPU 优先级（避免 GUI 卡顿）
- 不实现性能基准（tests/perf 留给后续）
- 不改变默认 max_concurrent_copies=2

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.9 | `ManagerRuntimeMixin._dispatch_loop()` 已就绪 |
| 1.3 | `Config.get("sync.max_concurrent_copies", 2)` |

## 3. 接口契约

```python
"""src/utils/system.py — Windows IO 优先级与磁盘速度检测。"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

PROCESS_MODE_BACKGROUND_BEGIN: int = 0x00100000
PROCESS_MODE_BACKGROUND_END: int = 0x00200000


def set_low_priority_io() -> bool:
    """将当前进程设为后台 IO 优先级。

    Returns: True 设置成功，False 失败（非 Windows 或权限不足）。
    """


def restore_normal_priority() -> bool:
    """恢复正常 IO 优先级。

    Returns: True 恢复成功。
    """


@contextmanager
def low_priority_context() -> Iterator[None]:
    """with 块内降低 IO 优先级，退出时恢复（异常安全）。"""


def is_slow_disk(path: Path, cache_ttl: int = 300) -> bool:
    """判断目标路径所在磁盘是否为慢速（USB / 机械盘）。

    通过 1KB 写测试判定，结果缓存 cache_ttl 秒。
    Args: path: 目标路径，cache_ttl: 缓存有效秒数。
    Returns: True 表示慢盘。
    """


def clear_slow_disk_cache() -> None:
    """清除慢盘检测缓存。"""
```

修改 `SyncManager` / `ManagerRuntimeMixin`：
- `_dispatch_loop` 整体包入 `low_priority_context`
- 新增私有方法 `_effective_workers(target_path: Path) -> int`：慢盘返回 1，否则返回 `_max_workers()`
- worker 提交任务时按目标盘自适应（可选：信号量限流）

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| API 调用方式 | ctypes.windll.kernel32 | 标准库可用，无新依赖 | 非 Windows 平台必须降级（返回 False） |
| 慢盘检测 | 1KB 临时文件写+fsync 计时 | 跨盘类型通用 | 不能频繁测；缓存 5 分钟 |
| 慢盘阈值 | 单次 fsync > 50ms 判定为慢 | 经验值 | 测试时清缓存避免误判 |
| 上下文管理 | `@contextmanager` | with 块异常安全 | finally 恢复必须做 |
| CPU 优先级 | **不动** | 否则 GUI 线程卡顿 | 仅改 IO 优先级 |
| 慢盘缓存 | 模块级 dict + 锁 | 简单 | clear API 给测试用 |

## 5. 验收标准

- [ ] `src/utils/system.py` 存在，含 5 个公共函数
- [ ] `set_low_priority_io()` 在 Windows 上调用 SetPriorityClass，非 Windows 返回 False
- [ ] `restore_normal_priority()` 调用 PROCESS_MODE_BACKGROUND_END
- [ ] `low_priority_context()` 是 contextmanager；with 块内降低，退出恢复
- [ ] `low_priority_context()` 块内抛异常时仍恢复（finally 保证）
- [ ] `is_slow_disk()` 用 1KB 文件写测试 + fsync 计时
- [ ] `is_slow_disk()` 同一磁盘 5 分钟内复用缓存结果
- [ ] `is_slow_disk()` 临时文件用后清理
- [ ] `is_slow_disk()` 写测试异常时返回 False（不阻塞流程）
- [ ] `clear_slow_disk_cache()` 清除全部缓存
- [ ] `ManagerRuntimeMixin._dispatch_loop` 整体包入 low_priority_context
- [ ] 调度循环退出时 IO 优先级正确恢复
- [ ] 新增 `_effective_workers(target_path)` 在慢盘时返回 1
- [ ] 测试用 mock ctypes 验证 API 调用，不依赖真实 Windows 调用结果
- [ ] 无裸 print，日志走 `get_app_logger`
- [ ] 公共函数有类型注解 + docstring
- [ ] system.py ≤ 300 行，函数 ≤ 50 行
- [ ] manager.py / manager_runtime.py 修改后仍 ≤ 300 行
- [ ] pytest tests/unit/test_system.py -v 全绿

## 6. 测试要点

- set_low_priority_io: mock ctypes → 调用了 SetPriorityClass with BEGIN flag
- restore_normal_priority: 调用了 SetPriorityClass with END flag
- low_priority_context: 进入调用 set，退出调用 restore
- low_priority_context: 块内抛异常 → restore 仍被调用
- is_slow_disk: 临时文件被清理（写后 path.exists() == False）
- is_slow_disk: 同一路径连续两次调用 → 第二次走缓存（mock 仅触发一次 fsync）
- is_slow_disk: 写测试抛异常 → 返回 False
- clear_slow_disk_cache: 调用后下次 is_slow_disk 重新检测
- _effective_workers: 慢盘 → 1
- _effective_workers: 普通盘 → max_workers
- 平台兼容：sys.platform != 'win32' 时所有 API 静默失败不抛异常

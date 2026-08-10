# 任务卡：4.4 重试队列（文件锁定）

> 规划者：planner-window (Kiro)
> 创建时间：2026-05-19 22:21:27
> 任务卡版本：4.4-v1
> 对应开发步骤：docs/dev-steps/04-stage4-system.md 步骤 4.4

## 1. 任务范围

做：
- 新增 `src/retry_queue.py`（RetryItem + RetryQueue）
- 新增 `tests/unit/test_retry_queue.py`
- 在 `src/manager_executor.py` 的 PermissionError 分支接入 retry_queue.add()

不做：
- 不持久化到 sync_state（留给 5.4 启动恢复）
- 不集成 tray 通知（可选但非必须）
- 不改 Syncer 本身

## 2. 依赖检查

| 步骤 | 接口 | 确认 |
|------|------|------|
| 2.4 | `Syncer.copy_file()` 抛 `PermissionError` | ✅ |
| 2.9 | `ManagerExecutor._execute_task()` catch 异常分支 | ✅ |
| 2.9 | `SyncManager._enqueue_event()` 用于重新入队 | ✅ |

## 3. 接口契约

```python
"""文件锁定重试队列：被占用文件定时重试，超时放弃。"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from src.logger import get_app_logger


@dataclass
class RetryItem:
    """单个重试条目。"""

    pair_id: str
    src: Path
    dst: Path
    operation: str  # "copy" | "delete" | "rename"
    retry_count: int = 0
    next_retry: float = 0.0
    last_error: str = ""


class RetryQueue:
    """文件锁定重试队列。

    Args:
        on_retry_success: 重试成功时的回调（pair_id, src, dst, operation）。
        max_retries: 最大重试次数（默认 30，约 5 分钟）。
        interval_seconds: 重试间隔秒数。
    """

    def __init__(
        self,
        on_retry_success: Optional[Callable[[str, Path, Path, str], None]] = None,
        max_retries: int = 30,
        interval_seconds: int = 10,
    ) -> None: ...

    def start(self) -> None:
        """启动重试线程。幂等。"""

    def stop(self) -> None:
        """停止重试线程并等待退出。幂等。"""

    def add(self, pair_id: str, src: Path, dst: Path, operation: str, error: Exception) -> None:
        """添加重试条目。同一 src 已在队列时合并（更新 operation/dst）。

        Args:
            pair_id: 同步对 ID。
            src: 源文件路径。
            dst: 目标文件路径。
            operation: 操作类型。
            error: 触发重试的原始异常。
        """

    def remove(self, src: Path) -> None:
        """从队列移除指定条目（文件已被 watchdog 新事件处理时）。"""

    def get_pending(self) -> list[RetryItem]:
        """返回当前队列快照。"""

    def __len__(self) -> int:
        """队列当前条目数。"""
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 回调模式 vs 直接依赖 Syncer | 回调 `on_retry_success` | 解耦，RetryQueue 不依赖 Syncer/Manager | — |
| 文件可读检测 | `open(src, 'rb')` 立即关闭 | 最轻量的锁检测 | open 后必须立即 close |
| 重试循环等待 | `Event.wait(timeout=1)` | 可快速响应 stop | 不用 sleep |
| 去重 key | `str(src)` | 同一源文件只保留一条 | as_posix() 统一 |
| 超时放弃 | WARNING 日志 + 移除 | 不阻塞、不丢静默 | 日志包含路径和重试次数 |
| 线程安全 | Lock 保护 _items 字典 | add/remove/retry 可能并发 | — |
| daemon 线程 | True | 主程序退出不卡 | stop 时仍需 join |

## 5. 验收标准

- [ ] `src/retry_queue.py` 存在，含 RetryItem + RetryQueue
- [ ] RetryQueue.start() 启动 daemon 线程，幂等
- [ ] RetryQueue.stop() 设置 Event 并 join，幂等
- [ ] RetryQueue.add() 新文件入队，retry_count=0，next_retry=now+interval
- [ ] RetryQueue.add() 同一 src 重复调用不重复入队（合并）
- [ ] RetryQueue.remove(src) 移除条目，不存在时不报错
- [ ] RetryQueue.get_pending() 返回快照列表（深拷贝或新列表）
- [ ] len(queue) 返回当前条目数
- [ ] 重试循环：每秒检查一次 ready 条目（next_retry <= now）
- [ ] ready 条目：open(src, 'rb') 成功 → 调用 on_retry_success → 移除
- [ ] ready 条目：open 失败 → retry_count += 1，next_retry 更新
- [ ] retry_count >= max_retries → WARNING 日志 + 移除
- [ ] 重试循环异常不崩溃（外层 try-except 兜底）
- [ ] 使用 Event.wait(1) 替代 sleep
- [ ] Lock 保护所有 _items 访问
- [ ] manager_executor.py 中 PermissionError 分支调用 retry_queue.add()
- [ ] 无裸 print，日志走 get_app_logger
- [ ] 所有公共函数有类型注解 + docstring
- [ ] retry_queue.py ≤ 300 行，函数 ≤ 50 行
- [ ] pytest tests/unit/test_retry_queue.py -v 全绿

## 6. 测试要点

- add: 新文件 → 队列长度 +1
- add: 同一 src 再次 add → 长度不变，operation 更新
- remove: 存在的 src → 长度 -1
- remove: 不存在的 src → 不报错
- get_pending: 返回当前条目列表
- 重试成功: mock open 不抛异常 → on_retry_success 被调用 → 条目移除
- 重试失败: mock open 抛 PermissionError → retry_count 增加
- 超时放弃: retry_count >= max_retries → 移除 + WARNING 日志
- start/stop: 幂等，线程正确启停
- 并发安全: 多线程同时 add/remove 不报错

# 任务卡：5.3 回环检测（LoopGuard）

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-19 23:01:17
> 任务卡版本：5.3-v1
> 对应开发步骤：docs/dev-steps/05-stage5-robustness.md 步骤 5.3

## 1. 任务范围

做：
- 新增 `src/core/loop_guard.py`（LoopGuard 类）
- 修改 `src/manager_runtime.py`：_run_task 中同步前 mark、watcher 回调中 is_loop 过滤
- 新增定期 clear_expired 调度
- 新增 `tests/unit/test_loop_guard.py`

不做：
- 不改 Syncer / FolderWatcher 的公共接口
- 不改 ManagerExecutor
- 不做集成测试（5.7 覆盖）

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.9 | `ManagerRuntimeMixin._run_task()` — 同步前 pause target、同步后 resume |
| 2.7 | `FolderWatcher` callback 签名 `(FileEvent) -> None` |

## 3. 接口契约

```python
"""src/core/loop_guard.py — 防止双向同步回环。"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from src.logger import get_app_logger


class LoopGuard:
    """记录同步产生的写操作路径，过滤回声事件。

    同步前 mark(target_path)，watcher 收到事件时 is_loop(path) 判断是否为回声。
    TTL 过期后标记自动失效，允许用户修改该文件时正常同步。

    Args:
        ttl_seconds: 标记有效期秒数（默认 5.0）。
    """

    def __init__(self, ttl_seconds: float = 5.0) -> None: ...

    def mark(self, path: Path) -> None:
        """同步前标记目标路径。

        Args: path: 即将被同步写入的目标文件路径。
        """

    def is_loop(self, path: Path) -> bool:
        """判断事件是否为同步回声。

        Args: path: watcher 报告的事件路径。
        Returns: True 表示是回声，应丢弃。
        """

    def clear_expired(self) -> None:
        """清除所有已过期的标记（防止内存膨胀）。"""

    def __len__(self) -> int:
        """当前有效标记数。"""
```

### manager_runtime.py 修改点

1. `__init__` 中（通过 SyncManager.__init__）创建 `self._loop_guard = LoopGuard()`
2. `_make_watchers` 的 callback lambda 中加 `if self._loop_guard.is_loop(event.src_path): return`
3. `_run_task` 的同步前（pause 之后）加 `self._loop_guard.mark(target_path)`
4. `_dispatch_loop` 每 60 秒调用一次 `self._loop_guard.clear_expired()`

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 路径标准化 | `os.path.normcase(str(path.resolve()))` | Windows 不区分大小写 | resolve() 在设备拔出时抛 OSError，需 try |
| TTL 默认值 | 5 秒 | watcher 事件延迟通常 < 1 秒，5 秒留余量 | 太长会吞用户快速编辑 |
| 存储结构 | `dict[str, float]`（key=标准化路径, value=mark时间） | O(1) 查询 | — |
| 清理频率 | 每 60 秒 | 万级文件同步时 marks 最多几千条 | 不要每次 is_loop 都清理（性能） |
| 与 pause/resume 配合 | 双重保险 | pause 覆盖大部分，LoopGuard 兜底漏网事件 | 不能只靠 LoopGuard，也不能只靠 pause |
| 线程安全 | threading.Lock | mark/is_loop/clear 多线程并发 | — |

## 5. 验收标准

- [ ] `src/core/loop_guard.py` 存在，含 LoopGuard 类
- [ ] mark(path) 记录标准化路径和时间
- [ ] is_loop(path) TTL 内返回 True
- [ ] is_loop(path) TTL 过期返回 False
- [ ] is_loop(path) 未 mark 的路径返回 False
- [ ] 路径标准化使用 `os.path.normcase`（Windows 大小写无关）
- [ ] mark/is_loop 中 path.resolve() 失败时不崩溃（try/except 降级）
- [ ] clear_expired() 移除所有过期条目
- [ ] clear_expired() 后 len(guard) 只保留有效条目
- [ ] __len__ 返回当前有效标记数
- [ ] 所有公共方法线程安全（Lock 保护）
- [ ] manager_runtime._make_watchers 的 callback 中加入 is_loop 过滤
- [ ] manager_runtime._run_task 中同步前调用 mark(target_path)
- [ ] _dispatch_loop 每 60 秒调用 clear_expired
- [ ] 无裸 print，日志走 get_app_logger
- [ ] 公共函数有类型注解 + docstring
- [ ] loop_guard.py ≤ 300 行，函数 ≤ 50 行
- [ ] manager_runtime.py 修改后仍 ≤ 300 行
- [ ] pytest tests/unit/test_loop_guard.py -v 全绿

## 6. 测试要点

- mark + is_loop: mark 后立即 is_loop → True
- is_loop: 未 mark 的路径 → False
- is_loop: TTL 过期后 → False
- 大小写无关: mark("A.txt") → is_loop("a.txt") == True（Windows）
- resolve 失败: mock resolve 抛 OSError → 不崩溃，降级处理
- clear_expired: mark 后等 TTL → clear → len == 0
- clear_expired: mark 后立即 clear → len 不变（未过期）
- __len__: 多次 mark → 正确计数
- 线程安全: 多线程并发 mark + is_loop 不报错
- 集成: mock FolderWatcher callback 验证 is_loop 过滤生效

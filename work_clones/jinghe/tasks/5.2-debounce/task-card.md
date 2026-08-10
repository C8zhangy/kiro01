# 任务卡：5.2 事件去抖动与爆发检测

> 规划者：planner-window (Kiro)
> 创建时间：2026-05-19 22:48:10
> 任务卡版本：5.2-v1
> 对应开发步骤：docs/dev-steps/05-stage5-robustness.md 步骤 5.2

## 1. 任务范围

做：
- 在 `src/core/watcher.py` 新增 `DebounceFilter` 和 `EventBurstDetector` 两个类
- 修改 `FolderWatcher` 接入 `DebounceFilter`（可选参数，默认关闭）
- 新增 `tests/unit/test_debounce.py`

不做：
- 不修改 manager.py（爆发模式的目录级扫描集成留给后续）
- 不改变 FolderWatcher 现有接口（只加可选参数）
- 不引入新依赖

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.7 | `FolderWatcher.__init__(root, source_id, callback, filter)` |
| 2.7 | `FileEvent(type, src_path, dest_path, is_directory, timestamp, source_id)` |

## 3. 接口契约

```python
# 新增到 src/core/watcher.py

from collections import defaultdict, deque
import threading
import time
from typing import Callable, List


class DebounceFilter:
    """合并时间窗口内同一文件的多次事件，窗口结束后批量 flush。

    Args:
        window_seconds: 去抖窗口秒数（默认 1.0）。
        flush_callback: 窗口结束时调用，参数为合并后的事件列表。
    """

    def __init__(
        self,
        window_seconds: float = 1.0,
        flush_callback: Callable[[List[FileEvent]], None] | None = None,
    ) -> None: ...

    def feed(self, event: FileEvent) -> None:
        """接收事件。同一 src_path 保留最新；删除事件不合并（直接 flush）。

        Args: event: 文件系统事件。
        """

    def flush(self) -> None:
        """立即 flush 所有待处理事件（程序退出时调用）。"""

    def cancel(self) -> None:
        """取消待定 timer，不 flush（stop 时调用）。"""


class EventBurstDetector:
    """检测短时间内同一目录下的事件爆发。

    Args:
        threshold: 触发爆发的事件数阈值（默认 100）。
        window: 检测窗口秒数（默认 1.0）。
    """

    def __init__(self, threshold: int = 100, window: float = 1.0) -> None: ...

    def feed(self, event: FileEvent) -> bool:
        """接收事件，返回 True 表示该目录已进入爆发模式。

        Args: event: 文件系统事件。
        Returns: True 表示爆发，调用方应改为目录级扫描。
        """

    def reset(self, dir_path: Path) -> None:
        """重置指定目录的计数器。

        Args: dir_path: 目录路径。
        """
```

`FolderWatcher.__init__` 新增可选参数：
```python
def __init__(
    self,
    root: Path,
    source_id: str,
    callback: Callable[[FileEvent], None],
    exclude_filter: ExcludeFilter | None = None,
    debounce_seconds: float = 0.0,   # 0 = 关闭去抖
) -> None: ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 删除事件不合并 | 直接 flush | 连续删多个文件每个都要处理 | 不能用 path 去重删除事件 |
| Timer 重置策略 | cancel 旧 + 创建新 | 每次 feed 重置窗口 | 必须在锁内 cancel+create（竞态） |
| 爆发检测 key | `event.src_path.parent` | 目录级别检测 | 根目录事件 parent 是自身 |
| 滑动窗口 | deque + popleft | O(1) 移除过期事件 | defaultdict(deque) 不自动清理 |
| FolderWatcher 集成 | debounce_seconds=0 默认关闭 | 不破坏现有行为 | 0 时不创建 DebounceFilter |
| flush 时机 | Timer 到期 OR 显式 flush() | 程序退出时不丢事件 | stop() 时调 flush() 不是 cancel() |

## 5. 验收标准

- [ ] `DebounceFilter` 类存在，含 feed/flush/cancel 方法
- [ ] feed: 同一 src_path 多次 modified → 窗口结束只 flush 一次
- [ ] feed: 删除事件不合并，立即 flush
- [ ] feed: 不同 src_path 各自独立去抖
- [ ] flush: 立即触发 flush_callback，清空 pending
- [ ] cancel: 取消 timer，不触发 flush_callback
- [ ] Timer 在锁内 cancel + 重建（无竞态）
- [ ] `EventBurstDetector` 类存在，含 feed/reset 方法
- [ ] feed: 窗口内事件数 < threshold → 返回 False
- [ ] feed: 窗口内事件数 >= threshold → 返回 True
- [ ] feed: 窗口外旧事件自动过期（滑动窗口）
- [ ] reset: 清除指定目录计数器
- [ ] `FolderWatcher.__init__` 新增 debounce_seconds 参数，默认 0
- [ ] debounce_seconds=0 时行为与原来完全一致（不创建 DebounceFilter）
- [ ] debounce_seconds>0 时事件经 DebounceFilter 后再触发 callback
- [ ] FolderWatcher.stop() 时调用 DebounceFilter.flush() 不丢事件
- [ ] 无裸 print，日志走 get_app_logger
- [ ] 公共函数有类型注解 + docstring
- [ ] watcher.py 修改后 ≤ 300 行（若超则拆分）
- [ ] pytest tests/unit/test_debounce.py -v 全绿

## 6. 测试要点

- DebounceFilter.feed: 同路径 10 次 modified → flush_callback 收到 1 个事件
- DebounceFilter.feed: 删除事件 → 立即 flush，不等窗口
- DebounceFilter.feed: 不同路径 → 各自独立，flush 收到多个事件
- DebounceFilter.flush: 显式调用 → 立即触发 callback
- DebounceFilter.cancel: 调用后 timer 不触发 callback
- EventBurstDetector.feed: 9 次 < threshold=10 → False
- EventBurstDetector.feed: 第 10 次 → True
- EventBurstDetector.feed: 窗口外事件过期 → 重新计数
- EventBurstDetector.reset: 清零后重新计数
- FolderWatcher: debounce_seconds=0 → callback 直接触发（不经 filter）
- FolderWatcher: debounce_seconds=0.5 → 多次事件合并后触发

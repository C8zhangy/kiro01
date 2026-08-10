# 任务卡：4.3 设备监控（移动硬盘）

> 规划者：planner-window (Kiro)
> 创建时间：2026-05-19 21:55:11
> 任务卡版本：4.3-v1
> 对应开发步骤：docs/dev-steps/04-stage4-system.md 步骤 4.3

## 1. 任务范围

做：
- 在 `src/manager.py` 的 SyncManager 新增 3 个 per-pair 方法：`pause_pair`、`resume_pair`、`restart_watcher`
- 新增 `src/device_monitor.py`（DeviceMonitor 类）
- 新增 `tests/unit/test_device_monitor.py` 单元测试
- 新增 `tests/manual/device_monitor_smoke.py` 手动烟雾测试

不做：
- 不集成到 main.py（后续步骤）
- 不实现 WMI 设备事件（轮询方案足够）
- 不修改 tray.py / notify_throttle.py（只调用 notify）

## 2. 依赖检查

| 步骤 | 接口 | 确认 |
|------|------|------|
| 2.9 | `SyncManager.get_pairs() -> list[SyncPair]` | ✅ 已确认 |
| 2.9 | `SyncManager.pause_all()` / `resume_all()` | ✅ 已有，本步骤参照实现 per-pair 版 |
| 2.9 | `SyncManager.trigger_manual_sync(pair_id: str)` | ✅ 已确认 |
| 4.2 | `TrayIcon.notify(title, message, icon_type, timeout_seconds) -> bool` | ✅ 已确认 |

**注意**：`pause_pair` / `resume_pair` / `restart_watcher` 目前不存在，本步骤需新增。

## 3. 接口契约

### src/manager.py 新增方法（在 SyncManager 类中）

```python
def pause_pair(self, pair_id: str) -> None:
    """暂停指定同步对的 watcher。

    Args: pair_id: 同步对标识。
    Raises: KeyError: pair_id 不存在时。
    """

def resume_pair(self, pair_id: str) -> None:
    """恢复指定同步对的 watcher。

    Args: pair_id: 同步对标识。
    Raises: KeyError: pair_id 不存在时。
    """

def restart_watcher(self, pair_id: str) -> None:
    """重建指定同步对的 watcher（旧 observer 失效后用）。

    Args: pair_id: 同步对标识。
    Raises: KeyError: pair_id 不存在时。
    """
```

### src/device_monitor.py

```python
"""移动设备可访问性监控器。"""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from pathlib import Path
from typing import TYPE_CHECKING

from src.logger import get_app_logger

if TYPE_CHECKING:
    from src.gui.tray import TrayIcon
    from src.manager import SyncManager, SyncPair

APP_NAME: str = "镜合"
DEBOUNCE_COUNT: int = 2
ACCESS_CHECK_TIMEOUT: float = 1.0


class DeviceMonitor:
    """后台轮询同步路径可访问性，断开时暂停、重连时恢复。

    Args:
        manager: SyncManager 实例。
        tray: TrayIcon 实例（用于 notify）。
        interval: 轮询间隔秒数（默认 5）。
    """

    def __init__(
        self,
        manager: "SyncManager",
        tray: "TrayIcon",
        interval: int = 5,
    ) -> None: ...

    def start(self) -> None:
        """启动监控线程。重复调用是空操作。

        Raises: RuntimeError: manager 未启动时。
        """

    def stop(self) -> None:
        """停止监控线程并等待退出。重复调用是空操作。"""

    def is_running(self) -> bool:
        """监控线程是否在运行。

        Returns: True 表示运行中。
        """

    def get_disconnected_pairs(self) -> set[str]:
        """返回当前处于断开状态的 pair_id 集合。

        Returns: 断开中的 pair_id 集合。
        """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 轮询 vs WMI 事件 | 轮询 | 简单可靠，WMI 依赖重且不稳定 | 轮询间隔 5 秒足够，CPU < 1% |
| path.exists() 超时 | ThreadPoolExecutor + 1 秒 timeout | 网络盘可能卡住 | 必须用 futures 超时而非直接调用 |
| 去抖 | 连续 2 次同状态才确认 | 避免频繁拔插抖动 | 计数器 per-pair-per-side |
| pause_pair 实现 | 调用 watcher.pause() | 与 pause_all 一致 | G2：加锁保护 _watchers 字典 |
| restart_watcher | stop 旧 watcher + 创建新 watcher + start | observer 断开后不可恢复 | G3：先 stop 再 create，异常时不能丢 pair |
| 通知文本 | 用文件夹路径作为消息内容 | 用户能识别是哪个盘 | 路径可能很长，依赖 notify 自动截断 |
| stop 等待 | Event + join(timeout=interval+2) | 确保线程退出 | G2：用 Event 不用 bool |

## 4.1 易错点详解

### G2：线程同步 — stop_flag 和轮询循环

```python
class DeviceMonitor:
    def __init__(self, manager, tray, interval=5):
        self._manager = manager
        self._tray = tray
        self._interval = interval
        self._stop_flag = threading.Event()  # ← 不用 bool
        self._thread: threading.Thread | None = None
        self._states: dict[str, dict[str, bool]] = {}
        self._debounce: dict[str, dict[str, int]] = {}
        self._disconnected: set[str] = set()
        self._lock = threading.Lock()
        self._log = get_app_logger(__name__)

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return  # 幂等
        self._stop_flag.clear()
        self._thread = threading.Thread(
            target=self._check_loop, name="device-monitor", daemon=True
        )
        self._thread.start()

    def stop(self):
        self._stop_flag.set()
        if self._thread is not None:
            self._thread.join(timeout=self._interval + 2)
            self._thread = None
```

关键点：
- `_stop_flag` 必须是 `threading.Event()`，不是普通 bool
- start 幂等：已运行时不重复启动
- stop 后 join 等待线程退出，timeout 防死锁
- thread 设为 daemon，主程序退出不会卡住

### G1：异常处理 — _check_loop 不能崩溃

```python
def _check_loop(self):
    while not self._stop_flag.is_set():
        try:
            self._check_all_pairs()
        except Exception:
            self._log.exception("设备监控循环异常")
        self._stop_flag.wait(timeout=self._interval)  # ← 比 sleep 好，能立即响应 stop
```

关键点：
- 外层 try-except 兜底，循环不因单次异常退出
- `_stop_flag.wait(timeout=N)` 替代 `time.sleep(N)`，stop 时能立即退出
- exception 级日志包含完整 traceback

### G3：资源生命周期 — restart_watcher

```python
# 在 SyncManager 中
def restart_watcher(self, pair_id: str) -> None:
    with self._lock:
        if pair_id not in self._pairs:
            raise KeyError(pair_id)
        old_watchers = self._watchers.pop(pair_id, None)
        pair = self._pairs[pair_id]

    # 先停旧的（在锁外，避免死锁）
    if old_watchers is not None:
        self._stop_watchers(old_watchers)

    # 再建新的
    with self._lock:
        new_watchers = self._make_watchers(pair_id, pair.folder_a, pair.folder_b)
        self._watchers[pair_id] = new_watchers
        self._start_watchers(new_watchers)
```

关键点：
- stop 旧 watcher 在锁外执行（watcher.stop 可能阻塞）
- 新 watcher 在锁内赋值，保证原子性
- pair 不存在时 raise KeyError

### W1/G2：path.exists() 超时保护

```python
def _is_accessible(self, path: Path) -> bool:
    """带 1 秒超时的路径可访问性检查。"""
    def _check():
        try:
            return path.exists() and os.access(str(path), os.R_OK | os.W_OK)
        except OSError:
            return False

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_check)
        try:
            return future.result(timeout=ACCESS_CHECK_TIMEOUT)
        except (FuturesTimeout, Exception):
            return False
```

关键点：
- path.exists() 在网络盘/断开设备上可能永久阻塞
- 必须用 futures 超时包装
- 超时和异常都返回 False（不可访问）
- `os.access` 需要 `str(path)`（G4）

### G2：去抖逻辑

```python
def _update_debounce(self, pair_id: str, side: str, accessible: bool) -> bool:
    """返回 True 表示状态已确认变更（连续 DEBOUNCE_COUNT 次一致）。"""
    key = f"{pair_id}:{side}"
    old_state = self._states.get(pair_id, {}).get(side, True)

    if accessible == old_state:
        # 状态未变，清零计数
        self._debounce.pop(key, None)
        return False

    # 状态有变化，累计计数
    count = self._debounce.get(key, 0) + 1
    if count >= DEBOUNCE_COUNT:
        self._debounce.pop(key, None)
        return True  # 确认变更
    self._debounce[key] = count
    return False  # 还在去抖中
```

关键点：
- 连续 2 次检测到不同状态才确认（防抖动）
- 状态恢复一致时清零计数
- per-pair-per-side 独立去抖

## 5. 验收标准

- [ ] `src/device_monitor.py` 存在，含 DeviceMonitor 类
- [ ] DeviceMonitor.__init__ 接受 manager, tray, interval 参数
- [ ] DeviceMonitor.start() 启动后台 daemon 线程
- [ ] DeviceMonitor.start() 重复调用是空操作
- [ ] DeviceMonitor.stop() 设置 Event 并 join 线程
- [ ] DeviceMonitor.stop() 重复调用是空操作
- [ ] DeviceMonitor.is_running() 正确反映线程状态
- [ ] DeviceMonitor.get_disconnected_pairs() 返回断开的 pair_id 集合
- [ ] _check_loop 使用 Event.wait(timeout) 替代 sleep
- [ ] _check_loop 外层 try-except 兜底不崩溃
- [ ] _is_accessible 使用 futures 1 秒超时
- [ ] _is_accessible 对 OSError 返回 False
- [ ] 去抖逻辑：连续 2 次同状态才确认变更
- [ ] 断开时调用 manager.pause_pair(pair_id)
- [ ] 断开时调用 tray.notify（warning 类型）
- [ ] 重连时调用 manager.restart_watcher(pair_id)
- [ ] 重连时调用 manager.trigger_manual_sync(pair_id)
- [ ] 重连时调用 manager.resume_pair(pair_id)
- [ ] 重连时调用 tray.notify（info 类型）
- [ ] SyncManager.pause_pair(pair_id) 存在且暂停指定 pair 的 watcher
- [ ] SyncManager.resume_pair(pair_id) 存在且恢复指定 pair 的 watcher
- [ ] SyncManager.restart_watcher(pair_id) 存在且重建指定 pair 的 watcher
- [ ] pause_pair/resume_pair/restart_watcher 对不存在的 pair_id 抛 KeyError
- [ ] 多 pair 场景：断开一个不影响其他
- [ ] 无裸 print，日志走 get_app_logger
- [ ] 所有公共函数有类型注解 + docstring
- [ ] device_monitor.py ≤ 300 行，函数 ≤ 50 行
- [ ] manager.py 新增方法后仍 ≤ 300 行（若超则拆分）
- [ ] pytest tests/unit/test_device_monitor.py -v 全绿

## 6. 测试要点

- start: 线程启动，is_running → True
- start: 重复调用 → 不重复创建线程
- stop: 线程退出，is_running → False
- stop: 重复调用 → 不报错
- _is_accessible: 路径存在且可读写 → True
- _is_accessible: 路径不存在 → False
- _is_accessible: 超时（mock 阻塞）→ False
- 去抖: 1 次不可访问 → 不触发断开
- 去抖: 连续 2 次不可访问 → 触发断开
- 断开: 调用 pause_pair + notify（mock 验证）
- 重连: 调用 restart_watcher + trigger_manual_sync + resume_pair + notify
- 多 pair: pair_a 断开不影响 pair_b
- pause_pair: 暂停指定 pair 的 watcher（mock 验证）
- resume_pair: 恢复指定 pair 的 watcher（mock 验证）
- restart_watcher: 停旧建新（mock 验证）
- pause_pair/resume_pair/restart_watcher: 不存在 pair_id → KeyError

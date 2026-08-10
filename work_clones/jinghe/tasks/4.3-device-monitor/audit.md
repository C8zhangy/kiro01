# 审计报告：4.3 设备监控（移动硬盘）

> 审计员：auditor-window
> 审计时间：2026-05-19 22:13:42
> 任务卡版本：4.3-v1
> 审计结论：**PASS**
> REJECT 累计次数：0

---

## 1. 验收清单独立验证

| # | 验收标准 | 验证方法 | 结果 |
|---|---------|---------|------|
| 1 | `src/device_monitor.py` 存在，含 DeviceMonitor 类 | 文件存在，L22-217 定义 DeviceMonitor 类 | ✅ |
| 2 | DeviceMonitor.__init__ 接受 manager, tray, interval 参数 | L31-36: `def __init__(self, manager, tray, interval=5)` | ✅ |
| 3 | DeviceMonitor.start() 启动后台 daemon 线程 | L62-67: `threading.Thread(..., daemon=True)`；测试 test_start_stop_are_idempotent | ✅ |
| 4 | DeviceMonitor.start() 重复调用是空操作 | L57-58: `if thread is not None and thread.is_alive(): return`；测试断言同一线程 | ✅ |
| 5 | DeviceMonitor.stop() 设置 Event 并 join 线程 | L75: `self._stop_flag.set()`；L77: `thread.join(timeout=self._interval + 2)` | ✅ |
| 6 | DeviceMonitor.stop() 重复调用是空操作 | L73-74: `if thread is None: return`；测试 test_start_stop_are_idempotent | ✅ |
| 7 | DeviceMonitor.is_running() 正确反映线程状态 | L89-91: `thread is not None and thread.is_alive() and not self._stop_flag.is_set()` | ✅ |
| 8 | DeviceMonitor.get_disconnected_pairs() 返回断开的 pair_id 集合 | L99-100: `return set(self._disconnected)`；测试 test_disconnect_requires_two_failed_checks | ✅ |
| 9 | _check_loop 使用 Event.wait(timeout) 替代 sleep | L108: `self._stop_flag.wait(timeout=self._interval)` | ✅ |
| 10 | _check_loop 外层 try-except 兜底不崩溃 | L103-107: `while not ...: try: ... except Exception: self._log.exception(...)` | ✅ |
| 11 | _is_accessible 使用 futures 1 秒超时 | L137-148: `ThreadPoolExecutor` + `future.result(timeout=ACCESS_CHECK_TIMEOUT)`；测试 test_is_accessible_returns_false_on_timeout | ✅ |
| 12 | _is_accessible 对 OSError 返回 False | L133-134: `except OSError: return False` | ✅ |
| 13 | 去抖逻辑：连续 2 次同状态才确认变更 | L150-163: `count >= DEBOUNCE_COUNT`（DEBOUNCE_COUNT=2）；测试 test_disconnect_requires_two_failed_checks | ✅ |
| 14 | 断开时调用 manager.pause_pair(pair_id) | L189: `self._manager.pause_pair(pair.id)`；测试断言 `("pause", "pair-a")` | ✅ |
| 15 | 断开时调用 tray.notify（warning 类型） | L190-195: `self._tray.notify(..., icon_type="warning")`；测试断言 `notifications[-1][2] == "warning"` | ✅ |
| 16 | 重连时调用 manager.restart_watcher(pair_id) | L198: `self._manager.restart_watcher(pair.id)`；测试断言 `("restart", "pair-a")` | ✅ |
| 17 | 重连时调用 manager.trigger_manual_sync(pair_id) | L199: `self._manager.trigger_manual_sync(pair.id)`；测试断言 `("sync", "pair-a")` | ✅ |
| 18 | 重连时调用 manager.resume_pair(pair_id) | L200: `self._manager.resume_pair(pair.id)`；测试断言 `("resume", "pair-a")` | ✅ |
| 19 | 重连时调用 tray.notify（info 类型） | L201-205: `self._tray.notify(..., icon_type="info")`；测试断言 `notifications[-1][2] == "info"` | ✅ |
| 20 | SyncManager.pause_pair(pair_id) 存在且暂停指定 pair 的 watcher | L202-216: 取出 watchers 后调用 `.pause()`；测试 test_manager_pause_resume_pair | ✅ |
| 21 | SyncManager.resume_pair(pair_id) 存在且恢复指定 pair 的 watcher | L218-232: 取出 watchers 后调用 `.resume()`；测试 test_manager_pause_resume_pair | ✅ |
| 22 | SyncManager.restart_watcher(pair_id) 存在且重建指定 pair 的 watcher | L234-266: stop old → make new → start new；测试 test_manager_restart_watcher_stops_old_and_starts_new | ✅ |
| 23 | pause_pair/resume_pair/restart_watcher 对不存在的 pair_id 抛 KeyError | L212-213, L228-229, L244-245: `raise KeyError(pair_id)`；测试 test_manager_pair_methods_raise_for_unknown_pair | ✅ |
| 24 | 多 pair 场景：断开一个不影响其他 | 测试 test_multi_pair_disconnect_is_isolated | ✅ |
| 25 | 无裸 print，日志走 get_app_logger | device_monitor.py L11: `from src.logger import get_app_logger`，L47: `get_app_logger(__name__)`；无 print | ✅ |
| 26 | 所有公共函数有类型注解 + docstring | DeviceMonitor: 5 个公共方法均有 → 和 docstring；SyncManager: 3 个新增方法均有 → 和 docstring | ✅ |
| 27 | device_monitor.py ≤ 300 行，函数 ≤ 50 行 | 217 行；最长函数 `_apply_pair_state` 16 行 | ✅ |
| 28 | manager.py 新增方法后仍 ≤ 300 行 | 286 行 ✅ | ✅ |
| 29 | pytest tests/unit/test_device_monitor.py -v 全绿 | 独立运行：11 passed in 0.51s | ✅ |

## 2. 接口契约一致性

### manager.py 新增方法

| 接口 | 任务卡签名 | 实现签名 | 一致 |
|------|-----------|---------|------|
| `pause_pair` | `(pair_id: str) -> None` | `(pair_id: str) -> None` | ✅ |
| `resume_pair` | `(pair_id: str) -> None` | `(pair_id: str) -> None` | ✅ |
| `restart_watcher` | `(pair_id: str) -> None` | `(pair_id: str) -> None` | ✅ |

### device_monitor.py

| 接口 | 任务卡签名 | 实现签名 | 一致 |
|------|-----------|---------|------|
| `__init__` | `(manager, tray, interval=5) -> None` | `(manager, tray, interval=5) -> None` | ✅ |
| `start` | `() -> None` | `() -> None` | ✅ |
| `stop` | `() -> None` | `() -> None` | ✅ |
| `is_running` | `() -> bool` | `() -> bool` | ✅ |
| `get_disconnected_pairs` | `() -> set[str]` | `() -> set[str]` | ✅ |

## 3. 关键决策实现验证

| 决策 | 选择 | 实现验证 | 一致 |
|------|------|---------|------|
| 轮询 vs WMI 事件 | 轮询 | `_check_loop` + `Event.wait` 轮询方案 | ✅ |
| path.exists() 超时 | ThreadPoolExecutor + 1 秒 timeout | L137-148: futures 超时包装，偏离 `with` 但改进（见下方） | ✅+ |
| 去抖 | 连续 2 次同状态才确认 | L150-163: per-pair-per-side 计数，DEBOUNCE_COUNT=2 | ✅ |
| pause_pair 实现 | 调用 watcher.pause() | L215-216: `pair_watchers[0].pause()` / `[1].pause()` | ✅ |
| restart_watcher | stop 旧 + 创建新 + start | L247-259: pop old → stop → make new → assign → start | ✅ |
| 通知文本 | 用文件夹路径作为消息内容 | L208-209: `_format_pair_paths` 返回 `f"{folder_a}\n{folder_b}"` | ✅ |
| stop 等待 | Event + join(timeout=interval+2) | L75-77: `_stop_flag.set()` + `thread.join(timeout=self._interval + 2)` | ✅ |
| 线程安全 | DeviceMonitor 用 Lock | L46: `self._lock = threading.RLock()` ⚠️（应为 Lock，见下方） | ⚠️ |

### 偏离分析：_is_accessible 未用 with ThreadPoolExecutor

**任务卡写法**：
```python
with ThreadPoolExecutor(max_workers=1) as pool:
    future = pool.submit(_check)
    return future.result(timeout=ACCESS_CHECK_TIMEOUT)
```

**实际实现**：
```python
pool = ThreadPoolExecutor(max_workers=1)
future = pool.submit(check_access)
try:
    return future.result(timeout=ACCESS_CHECK_TIMEOUT)
except FuturesTimeout:
    ...
finally:
    pool.shutdown(wait=False, cancel_futures=True)
```

**偏离原因**：`with ThreadPoolExecutor(...)` 的 `__exit__` 调用 `shutdown(wait=True)`，当 worker 线程卡在网络盘上时，`with` 退出会阻塞，违背了超时保护的初衷。`shutdown(wait=False, cancel_futures=True)` 能真正放弃卡住的 worker。

**判定**：偏离合理且优于任务卡设计。任务卡的 `with` 写法在此场景下有潜在死锁风险。执行者的改进正确。

### 偏离分析：RLock vs Lock

**任务卡 G2 明确写道**："不要用 RLock（没有递归需求，Lock 更轻量）"。

**实际实现**：device_monitor.py L46 使用 `threading.RLock()`。

**分析**：检查所有 `with self._lock` 调用链：
- `_update_debounce`(L151) 在锁内，不递归调用其他锁内方法
- `_set_state`(L166) 在锁内，不递归
- `_apply_pair_state`(L171) 在锁内，但 `_handle_disconnect`/`_handle_reconnect` 在锁外(L183-186)
- `start`(L55), `stop`(L71/79), `is_running`(L89), `get_disconnected_pairs`(L99) 都在锁内，不递归

**结论**：不存在递归加锁需求，RLock 的使用违反了任务卡设计决策。但 RLock 在无递归场景下功能等价于 Lock，只是略重（每次 acquire/release 多一次判断）。**不构成阻塞性问题**。

## 4. 代码质量

| 检查项 | 结果 |
|--------|------|
| device_monitor.py 行数 | 217 行 ✅ (≤300) |
| manager.py 行数 | 286 行 ✅ (≤300) |
| 最长函数 | `_apply_pair_state` 16 行 ✅ (≤50) |
| 公共函数类型注解 | 8/8 ✅ |
| 公共函数 docstring | 8/8 ✅ |
| 裸 print | 0 ✅ |
| 吞异常 | 0 ✅ |
| 线程安全 | 所有共享状态均有锁保护 ✅ |
| Lock vs RLock | RLock ⚠️（违反设计决策，但功能等价） |

## 5. 测试质量

| 指标 | 值 |
|------|-----|
| 测试用例数 | 11 |
| pytest 结果 | 11 passed |
| 任务卡测试要点覆盖 | 16/16 全覆盖 |

测试要点逐项覆盖：

| 测试要点 | 对应测试函数 |
|---------|------------|
| start: 线程启动，is_running → True | test_start_stop_are_idempotent |
| start: 重复调用 → 不重复创建 | test_start_stop_are_idempotent |
| stop: 线程退出，is_running → False | test_start_stop_are_idempotent |
| stop: 重复调用 → 不报错 | test_start_stop_are_idempotent |
| _is_accessible: 路径存在且可读写 → True | test_is_accessible_true_for_existing_readable_path |
| _is_accessible: 路径不存在 → False | test_is_accessible_false_for_missing_path |
| _is_accessible: 超时 → False | test_is_accessible_returns_false_on_timeout |
| 去抖: 1 次不可访问 → 不触发断开 | test_disconnect_requires_two_failed_checks |
| 去抖: 连续 2 次 → 触发断开 | test_disconnect_requires_two_failed_checks |
| 断开: pause_pair + notify(warning) | test_disconnect_requires_two_failed_checks |
| 重连: restart + sync + resume + notify(info) | test_reconnect_restarts_syncs_resumes_and_notifies |
| 多 pair: 断开隔离 | test_multi_pair_disconnect_is_isolated |
| pause_pair: 暂停指定 watcher | test_manager_pause_resume_pair |
| resume_pair: 恢复指定 watcher | test_manager_pause_resume_pair |
| restart_watcher: 停旧建新 | test_manager_restart_watcher_stops_old_and_starts_new |
| 不存在 pair_id → KeyError | test_manager_pair_methods_raise_for_unknown_pair |

**额外亮点**：
- test_is_accessible_returns_false_on_timeout 验证了 `shutdown(wait=False, cancel_futures=True)` 被正确调用
- test_manager_restart_watcher_stops_old_and_starts_new 完整验证了 stop → make → start 流程

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| self-check 声明变更 | device_monitor.py(新增), manager.py(修改), test_device_monitor.py(新增), device_monitor_smoke.py(新增) |
| git diff 已跟踪文件 | manager.py（在声明内）；PROGRESS.md/docs/pyproject.toml 为历史遗留 |
| 未声明变更 | 无 |

## 7. 偏离与问题清单

### 阻塞性

无。

### 一般性

1. **device_monitor.py 使用 RLock 违反设计决策**：L46 `self._lock = threading.RLock()`，任务卡 G2 明确要求用 Lock（"不要用 RLock，没有递归需求，Lock 更轻量"）。当前代码无递归加锁需求，RLock 功能等价但略重。建议后续涉及此文件时改为 Lock。

### 改进建议

1. **self-check 格式**：当前 5 节（文件变更清单、验收覆盖、测试记录、偏离声明、已知问题），规定为 3 节（文件变更清单、偏离声明、已知问题）。多出的"验收覆盖"和"测试记录"虽有信息价值，但增加审计员 token 负担。建议后续自检回归 3 节格式。

2. **_is_accessible 偏离记录**：执行者合理偏离了任务卡的 `with ThreadPoolExecutor` 写法，改进了超时安全性。建议规划者更新 gpt55-easy-mistakes.md，将"with ThreadPoolExecutor 在超时场景下的隐患"补充为新易错点。

## 8. 审计结论

**PASS**

- 阻塞性问题：0
- 一般性问题：1（RLock 违反设计决策，功能等价不阻塞）
- 改进建议：2

实现质量优秀：接口签名完全一致、7 项设计决策正确落地（1 项合理改进优于原设计）、编码规范无违规（除 RLock）、测试全覆盖。restart_watcher 的异常恢复机制（L260-266 回退到旧 watcher）和 _is_accessible 的 shutdown 改进都超出了任务卡要求。

## 9. 给执行者的具体修复建议

无（PASS，无需返工）。

一般性问题建议后续涉及 device_monitor.py 时修复：
- `src/device_monitor.py` L46：将 `self._lock = threading.RLock()` 改为 `self._lock = threading.Lock()`

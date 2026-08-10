# 自检报告：4.3 设备监控（移动硬盘）

> 执行者：executor-window / GPT-5.5
> 完成时间：2026-05-19 22:08:32
> 任务卡版本：4.3-v1
> 测试状态：PASSED

## 1. 文件变更清单

- src/device_monitor.py（新增）
- src/manager.py（新增 pause_pair / resume_pair / restart_watcher）
- tests/unit/test_device_monitor.py（新增）
- tests/manual/device_monitor_smoke.py（新增）

## 2. 验收覆盖

- DeviceMonitor 支持 start / stop / is_running / get_disconnected_pairs。
- 轮询线程使用 threading.Event，重复 start / stop 幂等。
- _check_loop 使用 Event.wait(timeout)，外层 except Exception 记录日志。
- _is_accessible 使用 ThreadPoolExecutor + 1 秒 futures timeout，OSError / timeout / 异常均返回 False。
- 去抖逻辑按 pair + side 独立计数，连续 2 次确认状态变化。
- 断开时调用 manager.pause_pair 并发送 warning 通知。
- 重连时按 restart_watcher -> trigger_manual_sync -> resume_pair 顺序恢复，并发送 info 通知。
- SyncManager 新增 per-pair pause / resume / restart，未知 pair_id 抛 KeyError。
- 多 pair 场景下单个 pair 断开不影响其他 pair。
- device_monitor.py 217 行，manager.py 286 行，均满足任务卡行数约束。

## 3. 测试记录

- `python -m pytest tests/unit/test_device_monitor.py -v`：11 passed
- `python -m pytest tests/integration/test_manager_basic.py -v`：11 passed
- `python tests/manual/device_monitor_smoke.py`：exit code 0

说明：两次 pytest 在测试汇总后，当前 Windows 环境的 pytest atexit 临时目录清理输出了 `PermissionError`，但 pytest 进程退出码为 0，测试结果为 passed。

## 4. 偏离声明

- _is_accessible 没有使用 ThreadPoolExecutor 的 `with` 上下文；改为 `shutdown(wait=False, cancel_futures=True)`。原因是 `with ThreadPoolExecutor(...)` 在 future timeout 后退出上下文会等待 worker，无法真正避免卡住。

## 5. 已知问题

- 未集成到 main.py，符合任务卡“不做”范围。

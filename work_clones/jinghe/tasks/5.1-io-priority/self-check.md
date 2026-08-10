# 自检报告：5.1 IO 优先级与并发控制

> 执行者：executor-window (Kiro / Sonnet 4.6)
> 完成时间：2026-05-19 22:42:03
> 任务卡版本：5.1-v1
> 测试状态：PASSED

## 1. 文件变更清单
- src/utils/system.py（新增，174 行）
- src/manager_runtime.py（修改：import + _dispatch_loop 包入 low_priority_context + 新增 _effective_workers）
- tests/unit/test_system.py（新增，20 个测试用例）

## 2. 偏离声明
- `is_slow_disk` 在 `_measure_disk_speed` 外层加了 try-except，比任务卡描述更防御（任务卡只说内部处理，实际两层都处理）。合理扩展。
- `_effective_workers` 目前仅供调用，未接入 `_run_task` 的信号量限流（任务卡标注"可选"）。

## 3. 已知问题
无

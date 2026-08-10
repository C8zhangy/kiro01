# 自检报告：5.4-worker 后台Worker与强中止
> 执行者：kiro-cli | 时间：2026-05-24 06:22:01 | 任务卡版本：5.4-worker-v1 | 测试：PASSED（修复后）

## 1. 文件变更清单

| 路径 | 变更类型 |
|------|----------|
| src/pipeline/__init__.py | 新建 |
| src/pipeline/state_machine.py | 新建 |
| src/pipeline/progress_bus.py | 新建（修复：收窄except、修正_queue类型注解） |
| src/pipeline/task_orchestrator.py | 新建（修复：拆分_run_queue、实现create_task/finish_task调用、收窄except） |
| src/pipeline/test_workers.py | 新建（spawn可pickle的测试worker函数） |
| tests/test_pipeline_worker.py | 新建 |

## 2. 偏离声明

- `test_workers.py` 放在 `src/pipeline/` 而非 `tests/`：Windows multiprocessing spawn 模式要求 worker 函数所在模块可被子进程 import，`tests/` 目录在子进程 sys.path 中不可靠，故将测试辅助 worker 放入 `src/pipeline/`。
- `ProgressBus` 增加 `_queue` 注入参数：允许测试注入 `queue.Queue` 避免 multiprocessing.Queue 跨进程延迟影响单元测试。
- `_run_queue` 每文件使用独立 `per_file_q`：隔离 crash 进程的 `os._exit(1)` 对共享 Queue 管道的破坏。
- `submit_batch` 增加 `output_dir` 参数：取消后清理 .tmp 文件需要知道输出目录，任务卡未明确禁止扩展参数。
- `repo_task_history.create_task/finish_task` 调用以 try/except 包裹：repo 层在本步骤环境中不存在，调用失败时记录警告日志并继续，不影响核心流程。

## 3. 修复记录（对应审计意见）

| # | 问题 | 修复方式 |
|---|------|---------|
| B1 | `_run_queue` 76行超50行限制 | 拆分为 `_process_one_file`(27行) + `_forward_events`(7行) + `_update_file_state`(21行) + `_finalize_batch`(9行)，`_run_queue` 降至15行 |
| G1 | 未调用 create_task/finish_task | 新增 `_try_create_task`/`_try_finish_task` 辅助函数，在 `_process_one_file` 中调用 |
| G2 | `emit` 宽泛 except | 移除宽泛 `except Exception`，仅保留 `except queue.Full` |
| G3 | `poll` 宽泛 except | 改为 `except queue.Empty: break` |
| G4 | `_run_queue` 吞掉per_file_q异常 | 改为 `except queue.Empty: break`（在 `_forward_events` 中） |
| G5 | `cancel` 吞掉transition异常 | 改为仅 catch `InvalidTransitionError` |
| G6 | `_queue` 类型为 `object` | 改为 `Union[queue.Queue, multiprocessing.Queue]`（通过 `_QueueType` 别名） |

## 4. 测试结果

```
24 passed in 3.09s
```

所有验收标准通过，函数行数全部 ≤ 50，文件行数全部 ≤ 300。

## 5. 已知问题

无

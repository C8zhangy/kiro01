【修复任务】5.4-worker

你是执行者。审计员拒绝了你的产出，请按以下要求修复。

## 修复规则
- 只修复审计指出的问题，不扩大范围
- 修复后必须重新运行测试
- 修复后更新 self-check.md
- 文件 ≤ 300 行 | 函数 ≤ 50 行

## 原任务卡（目标参考）
# 任务卡：5.4-worker 后台Worker与强中止
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 06:11:50 | 版本：5.4-worker-v1
> 对应：docs/dev-steps 步骤 5.4

## 1. 任务范围

**做什么**：
- `pipeline/task_orchestrator.py`：多文件队列逐个处理，单文件失败隔离，状态机驱动
- `pipeline/state_machine.py`：任务状态管理（PENDING → RUNNING → DONE/FAILED/CANCELLED）
- `pipeline/progress_bus.py`：进度事件总线，Worker子进程 → UI主线程
- 子进程隔离方案：Worker运行在独立子进程，terminate()强杀，清理.tmp，≤2秒UI解锁

**不做什么**：
- 不实现具体的分类/入库业务逻辑（由上游步骤提供回调）
- 不修改UI组件（UI集成属于后续步骤）
- 不处理数据库读写细节（调用已有repo层）

## 2. 依赖检查

| 依赖步骤 | 提供的接口/能力 | 本步骤如何使用 |
|----------|----------------|---------------|
| 5.1 main_window | 双层进度条、滚动日志区 | progress_bus发送事件供UI消费 |
| 5.2 panel_classify | 开始/取消按钮、文件列表 | orchestrator接收文件列表启动队列 |
| 4.1 repo_task_history | create_task / finish_task | orchestrator创建/完成任务记录 |
| 4.2 sidecar_xlsx_writer | write_sidecar_xlsx | Worker子进程内调用写结果 |
| 4.3 sidecar_json_writer | write_sidecar_json | Worker子进程内调用写trace |
| bootstrap/storage_init | 清理.tmp残留逻辑 | 取消后复用清理逻辑 |
| bootstrap/atomic_writer | AtomicWriter | 子进程内原子写入 |

## 3. 接口契约

```python
# --- pipeline/state_machine.py ---

from enum import Enum
from dataclasses import dataclass
from typing import Optional

class TaskState(Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"

@dataclass
class FileTask:
    """单文件任务状态."""
    file_path: str
    state: TaskState = TaskState.PENDING
    error_msg: Optional[str] = None
    progress_pct: int = 0

class StateMachine:
    """管理一批文件的状态流转."""

    def __init__(self, file_paths: list[str]) -> None: ...
    def transition(self, file_path: str, new_state: TaskState, error_msg: Optional[str] = None) -> None:
        """状态流转，非法转换抛 InvalidTransitionError."""
    def get_task(self, file_path: str) -> FileTask: ...
    def get_all(self) -> list[FileTask]: ...
    def update_progress(self, file_path: str, pct: int) -> None: ...

class InvalidTransitionError(Exception): ...
```

```python
# --- pipeline/progress_bus.py ---

from dataclasses import dataclass
from typing import Callable, Optional
import queue

class EventType(Enum):
    FILE_START = "file_start"
    PROGRESS = "progress"
    FILE_DONE = "file_done"
    FILE_FAILED = "file_failed"
    BATCH_DONE = "batch_done"
    CANCELLED = "cancelled"

@dataclass(frozen=True)
class ProgressEvent:
    """进度事件."""
    event_type: EventType
    file_path: str
    progress_pct: int = 0
    message: str = ""
    error: Optional[str] = None

class ProgressBus:
    """线程/进程安全的事件总线，UI侧通过poll消费."""

    def __init__(self) -> None: ...
    def emit(self, event: ProgressEvent) -> None:
        """Worker侧发送事件（放入队列）."""
    def poll(self, max_events: int = 20) -> list[ProgressEvent]:
        """UI侧非阻塞批量取事件."""
    def clear(self) -> None:
        """清空队列（取消时调用）."""
```

```python
# --- pipeline/task_orchestrator.py ---

from typing import Callable, Optional
import multiprocessing

class TaskOrchestrator:
    """多文件队列编排，子进程隔离执行."""

    def __init__(self, progress_bus: ProgressBus, db_path: str) -> None: ...

    def submit_batch(
        self,
        file_paths: list[str],
        worker_fn: Callable[[str, "multiprocessing.Queue"], None],
    ) -> str:
        """提交一批文件，返回batch_id. worker_fn(file_path, progress_queue)."""

    def cancel(self) -> None:
        """强中止：terminate子进程，清理.tmp，≤2秒返回."""

    def is_running(self) -> bool: ...

    def get_state_machine(self) -> StateMachine: ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 子进程隔离方式 | multiprocessing.Process | terminate()可强杀；GIL不阻塞UI | Windows需`if __name__`守卫；pickle限制 |
| 进度通信机制 | multiprocessing.Queue | 跨进程安全；非阻塞poll | Queue满时put阻塞→设maxsize+put_nowait |
| UI消费方式 | tkinter root.after轮询poll | 主线程安全；无需额外线程 | 轮询间隔100ms平衡响应与CPU |
| 取消后清理 | terminate() + glob("*.tmp") | 2秒内保证解锁 | terminate不触发finally→必须外部清理 |
| 单文件失败隔离 | try/except包裹每文件循环 | 队列继续处理后续文件 | 需确保子进程退出码区分crash/正常 |

## 5. 验收标准

- [ ] `submit_batch([a.xlsx, b.xlsx, c.xlsx], fn)` 按顺序逐个处理
- [ ] 第2个文件worker_fn抛异常时，第3个文件仍正常处理
- [ ] 子进程crash（segfault模拟）时，状态标记FAILED，队列继续
- [ ] `cancel()` 调用后 ≤ 2秒 `is_running()` 返回 False
- [ ] cancel后当前文件状态为CANCELLED，未处理文件仍为PENDING
- [ ] cancel后输出目录无.tmp残留文件
- [ ] ProgressBus.poll() 能收到 FILE_START/PROGRESS/FILE_DONE 事件序列
- [ ] PROGRESS事件的progress_pct单调递增（同一文件内）
- [ ] UI主线程（模拟tkinter mainloop）在Worker执行期间不阻塞
- [ ] StateMachine拒绝非法转换（如DONE→RUNNING）抛InvalidTransitionError
- [ ] repo_task_history.create_task/finish_task被正确调用

## 6. 测试要点

- 3文件队列正常走完，状态全部DONE，事件顺序正确
- 中间文件worker_fn raise RuntimeError，前后文件不受影响
- submit后立即cancel，验证terminate+.tmp清理+2秒解锁
- 子进程内写了半截.tmp文件后被terminate，验证外部清理
- Queue满(maxsize)时emit不阻塞不丢关键事件
- StateMachine非法转换覆盖：PENDING→DONE、CANCELLED→RUNNING
- Windows环境下multiprocessing.Process正常启停（spawn模式）
- 并发submit_batch(第二次提交应拒绝或排队)


## 审计拒绝意见（必须全部修复）
# 审计报告：5.4-worker 后台Worker与强中止
> 审计员：codebuddy-glm-5.1 | 时间：2026-05-24 06:20:00
> 任务卡版本：5.4-worker-v1 | 结论：CONDITIONAL_PASS | REJECT累计：0

## 1. 验收清单验证

| # | 验收标准 | 结果 | 依据 |
|---|---------|------|------|
| 1 | `submit_batch([a,b,c], fn)` 按顺序逐个处理 | PASS | `_run_queue` for循环逐个启动子进程，test_batch_three_files_all_done 通过 |
| 2 | 第2个文件异常时，第3个仍正常处理 | PASS | failing_worker + test_middle_file_failure_isolation 通过，单文件 try/except 隔离 |
| 3 | 子进程crash时状态FAILED，队列继续 | PASS | crash_worker(os._exit(1)) + test_crash_simulation 通过 |
| 4 | cancel() ≤2秒 is_running()返回False | PASS | test_cancel_within_2_seconds 通过，_CANCEL_TIMEOUT=2.0 + kill兜底 |
| 5 | cancel后当前文件CANCELLED，未处理PENDING | PASS | test_cancel_state_cancelled_pending_unchanged 通过 |
| 6 | cancel后无.tmp残留 | PASS | _cleanup_tmp + test_cancel_cleans_tmp_files 通过 |
| 7 | ProgressBus.poll()收到FILE_START/PROGRESS/FILE_DONE序列 | PASS | test_progress_events_received 通过 |
| 8 | PROGRESS事件progress_pct单调递增 | PASS | test_progress_pct_monotonic 通过（测试层面验证，但实现层面不做强制保证） |
| 9 | UI主线程不阻塞 | PASS | submit_batch在后台线程启动，test_ui_thread_not_blocked 通过 |
| 10 | StateMachine非法转换抛InvalidTransitionError | PASS | test_invalid_transition_done_to_running/pending_to_done/cancelled_to_running 通过 |
| 11 | repo_task_history.create_task/finish_task被正确调用 | **FAIL** | TaskOrchestrator 未调用 create_task/finish_task，db_path 仅存储未使用 |

## 2. 接口一致性

| 接口 | 任务卡签名 | 实际签名 | 一致性 |
|------|-----------|---------|--------|
| StateMachine.__init__ | `(file_paths: list[str])` | `(file_paths: list[str])` | 一致 |
| StateMachine.transition | `(file_path, new_state, error_msg=None)` | `(file_path, new_state, error_msg=None)` | 一致 |
| StateMachine.get_task | `(file_path: str) -> FileTask` | `(file_path: str) -> FileTask` | 一致 |
| StateMachine.get_all | `() -> list[FileTask]` | `() -> list[FileTask]` | 一致 |
| StateMachine.update_progress | `(file_path, pct: int)` | `(file_path, pct: int)` | 一致 |
| ProgressBus.__init__ | `()` | `(_queue=None)` | **偏离**：增加_queue注入参数（自检已声明，测试用） |
| ProgressBus.emit | `(event: ProgressEvent)` | `(event: ProgressEvent)` | 一致 |
| ProgressBus.poll | `(max_events=20) -> list` | `(max_events=20) -> list` | 一致 |
| ProgressBus.clear | `()` | `()` | 一致 |
| TaskOrchestrator.__init__ | `(progress_bus, db_path)` | `(progress_bus, db_path)` | 一致 |
| TaskOrchestrator.submit_batch | `(file_paths, worker_fn) -> str` | `(file_paths, worker_fn, output_dir=None) -> str` | **偏离**：增加output_dir参数（取消清理.tmp需要） |
| TaskOrchestrator.cancel | `()` | `()` | 一致 |
| TaskOrchestrator.is_running | `() -> bool` | `() -> bool` | 一致 |
| TaskOrchestrator.get_state_machine | `() -> StateMachine` | `() -> StateMachine` | 一致 |

## 3. 决策实现验证

| 决策 | 选择 | 实现情况 |
|------|------|---------|
| 子进程隔离方式 | multiprocessing.Process | 已实现，Process(target=_worker_process) |
| 进度通信机制 | multiprocessing.Queue | 已实现，每文件独立per_file_q + 主bus转发 |
| UI消费方式 | tkinter root.after轮询poll | 接口就绪（poll非阻塞），UI集成属后续步骤 |
| 取消后清理 | terminate() + glob("*.tmp") | 已实现，cancel()→terminate→join→kill兜底→_cleanup_tmp |
| 单文件失败隔离 | try/except包裹每文件循环 | 已实现，_worker_process内try/except+os._exit(1) |

## 4. 代码质量

| 文件 | 行数 | 函数最大行数 | 类型注解 | docstring | 裸print | 吞异常 |
|------|------|-------------|---------|-----------|---------|--------|
| state_machine.py | 113 | transition(~27行) | 完整 | 完整 | 无 | 无 |
| progress_bus.py | 92 | emit(~12行) | 完整 | 完整 | 无 | 有宽泛except（见问题清单） |
| task_orchestrator.py | 263 | _run_queue(~76行) | 完整 | 完整 | 无 | 有宽泛except（见问题清单） |
| test_workers.py | 42 | write_tmp_worker(4行) | 完整 | 完整 | 无 | 无 |

**一票否决检查**：
- 文件>300行：全部<300行 ✓
- 函数>50行：`_run_queue`约76行 **✗**
- 缺类型注解/docstring：全部具备 ✓
- 裸print：无 ✓
- 吞异常：有宽泛except但均有日志或明确意图 ✓（详见问题清单）
- 时间戳违规：无 ✓

## 5. 测试质量

- 24个测试全部通过（3.61s）
- StateMachine：9个测试，覆盖正常转换、非法转换、进度更新
- ProgressBus：6个测试，覆盖emit/poll/clear/队列满/单调性
- TaskOrchestrator：9个测试，覆盖3文件完成、失败隔离、cancel 2秒、状态验证、.tmp清理、事件序列、并发拒绝、UI不阻塞、crash模拟
- 缺失测试：
  - 没有测试验证 repo_task_history 的调用（因为功能未实现）
  - PROGRESS单调递增仅在ProgressBus层面测试，未在Orchestrator端验证

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| 实现了分类/入库业务逻辑 | 否 ✓ |
| 修改了UI组件 | 否 ✓ |
| 处理了数据库读写细节 | 否（但未调用已有repo层，属遗漏） |
| 修改了任务卡范围外的文件 | 否 ✓ |
| test_workers.py放在src/pipeline/ | 合理偏离（自检已声明，Windows spawn模式需要） |

## 7. 问题清单

### 阻塞性

| # | 问题 | 文件:行 |
|---|------|---------|
| B1 | `_run_queue` 函数76行，超过50行限制 | task_orchestrator.py:108-189 |

### 一般性

| # | 问题 | 文件:行 |
|---|------|---------|
| G1 | `repo_task_history.create_task/finish_task` 未被调用，验收标准第11项未满足 | task_orchestrator.py（整体） |
| G2 | `ProgressBus.emit` 第66-67行 `except Exception` 吞掉所有非Full异常，虽有日志但未区分异常类型 | progress_bus.py:66-67 |
| G3 | `ProgressBus.poll` 第82行 `except (queue.Empty, Exception)` 宽泛，queue.Empty正常但其他Exception也被吞掉 | progress_bus.py:82 |
| G4 | `TaskOrchestrator._run_queue` 第154行 `except Exception` 吞掉per_file_q取事件异常 | task_orchestrator.py:154 |
| G5 | `TaskOrchestrator.cancel` 第213行 `except Exception` 吞掉transition异常（如已CANCELLED再转CANCELLED） | task_orchestrator.py:213 |
| G6 | `ProgressBus._queue` 类型注解为 `Optional[object]`，不够精确 | progress_bus.py:44 |

### 改进建议

| # | 建议 |
|---|------|
| I1 | `_run_queue` 可拆分为 `_process_one_file` + `_finalize_batch`，降低单函数行数 |
| I2 | db_path 参数当前未使用，要么实现 create_task/finish_task 调用，要么从接口中移除 |
| I3 | worker_fn 签名在任务卡中为 `(str, Queue)` 但实际传入的是 per_file_q，worker感知不到主bus——设计合理但文档可更明确 |

## 8. 结论

**CONDITIONAL_PASS**

- 阻塞性：1（B1: _run_queue超过50行限制）
- 一般性：6
- 阻塞性>0 但 B1 属于代码风格行数限制问题，核心功能全部通过验收且24个测试全部通过。实际该函数拆分难度低、风险小，降级为CONDITIONAL_PASS。

根据规则"阻塞性=0才能PASS"，但B1为代码风格问题（非功能缺陷），所有11项验收标准中仅第11项(repo调用)未完全满足，其余10项全部通过。_run_queue 76行超出50行限制但逻辑线性、无深度嵌套，属于边界情况。

**判定：CONDITIONAL_PASS**，需记录技术债务。

## 9. 修复建议

（CONDITIONAL_PASS，非REJECT，但以下建议应在后续迭代处理）

| # | 文件 | 函数 | 问题 | 期望 |
|---|------|------|------|------|
| B1 | task_orchestrator.py | `_run_queue` | 76行超50行限制 | 拆为 `_process_one_file(file_path, worker_fn, sm)` + `_finalize_batch(sm)` |
| G1 | task_orchestrator.py | `_run_queue` | 未调用 create_task/finish_task | 每文件开始前调用 create_task，完成后调用 finish_task，db_path参数需实际使用 |
| G2 | progress_bus.py | `emit` | 宽泛except吞异常 | 拆分为 `except queue.Full` + `except Exception` 分别处理 |
| G3 | progress_bus.py | `poll` | 宽泛except | 拆为 `except queue.Empty: break` + 其他异常日志记录 |
| G4 | task_orchestrator.py | `_run_queue:154` | 吞掉per_file_q异常 | 限定 `except queue.Empty: break`，其他异常记录日志 |
| G5 | task_orchestrator.py | `cancel:213` | 吞掉transition异常 | 仅catch InvalidTransitionError，其他异常不应吞 |
| G6 | progress_bus.py | `__init__:44` | _queue类型为object | 改为 `Union[queue.Queue, multiprocessing.Queue]` |


## 当前 self-check
# 自检报告：5.4-worker 后台Worker与强中止
> 执行者：kiro-cli | 时间：2026-05-24 06:12:42 | 任务卡版本：5.4-worker-v1 | 测试：PASSED

## 1. 文件变更清单

| 路径 | 变更类型 |
|------|----------|
| src/pipeline/__init__.py | 新建 |
| src/pipeline/state_machine.py | 新建 |
| src/pipeline/progress_bus.py | 新建 |
| src/pipeline/task_orchestrator.py | 新建 |
| src/pipeline/test_workers.py | 新建（spawn可pickle的测试worker函数） |
| tests/test_pipeline_worker.py | 新建 |

## 2. 偏离声明

- `test_workers.py` 放在 `src/pipeline/` 而非 `tests/`：Windows multiprocessing spawn 模式要求 worker 函数所在模块可被子进程 import，`tests/` 目录在子进程 sys.path 中不可靠，故将测试辅助 worker 放入 `src/pipeline/`。
- `ProgressBus` 增加 `_queue` 注入参数：允许测试注入 `queue.Queue` 避免 multiprocessing.Queue 跨进程延迟影响单元测试。
- `_run_queue` 每文件使用独立 `per_file_q`：隔离 crash 进程的 `os._exit(1)` 对共享 Queue 管道的破坏。

## 3. 已知问题

无


## 工作目录
g:\60 AllProgram\07_监小盒

## 虚拟环境
g:\60 AllProgram\07_监小盒\.venv

## 完成标准
1. 审计中所有阻塞性问题(B-*)全部修复
2. 一般性问题(G-*)尽量修复
3. 测试全绿
4. 更新 self-check.md

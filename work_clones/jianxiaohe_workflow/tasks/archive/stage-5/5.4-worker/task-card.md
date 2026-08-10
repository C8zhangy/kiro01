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

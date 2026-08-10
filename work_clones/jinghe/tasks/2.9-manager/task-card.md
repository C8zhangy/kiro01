# 任务卡：2.9 同步管理器（调度核心）

> 规划者：planner-window
> 创建时间：2026-05-19 00:02:50
> 任务卡版本：2.9-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.9

## 1. 任务范围

做：实现 `src/manager.py`（3 个数据类 + `SyncManager` 类）+ `tests/integration/test_manager_basic.py`。
不做：去抖动（5.2）、回环检测（5.3）、IO 优先级（5.1）、目录级扫描兜底（5.x）；不做 GUI 集成（阶段三）。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 1.3 | `Config.get(key) -> Any`，键 `sync.mode`、`sync.conflict_strategy`、`sync.max_concurrent_copies`、`sync.chunk_size`、`exclude.patterns`、`delete.strategy` |
| 2.1 | `ExcludeFilter(patterns)` |
| 2.2/2.3 | `FolderScanner(root, filter).scan() -> dict[str, FileMetadata]`；`Comparator.diff(a, b) -> DiffResult`；`Comparator.quick_equal(a, b)` |
| 2.4/2.5 | `Syncer(delete_strategy, chunk_size).copy_file/delete_file/rename/make_dir/remove_dir/copy_symlink` 返回 `SyncResult` |
| 2.6 | `ConflictResolver(strategy, ask_callback).resolve(ConflictInfo) -> Resolution` |
| 2.7 | `FolderWatcher(root, source_id, callback, exclude_filter).start/stop/pause/resume`；`FileEvent` |
| 2.8 | `SyncState.load/save/save_async/get_pair/update_pair/add_in_progress/remove_in_progress/update_offset` |

## 3. 接口契约

```python
from __future__ import annotations
import threading
from dataclasses import dataclass, field
from pathlib import Path
from queue import PriorityQueue
from typing import Callable, Optional
from src.config import Config
from src.state import SyncState
from src.core.watcher import FileEvent
from src.core.conflict import ConflictInfo, Resolution


@dataclass
class SyncPair:
    """同步对元数据。"""
    id: str
    folder_a: Path
    folder_b: Path
    enabled: bool = True
    initial_sync_done: bool = False


@dataclass(order=True)
class SyncTask:
    """优先级任务。order=True 让 PriorityQueue 按 priority 排序。

    Attributes:
        priority: 越小越先执行（删除 0 / 重命名 1 / 小文件 2 / 中文件 3 / 大文件 4）
        seq: 同优先级时按入队顺序，避免比较 event 字段
        pair_id: 哪个同步对
        event: 触发事件
    """
    priority: int
    seq: int
    pair_id: str = field(compare=False)
    event: FileEvent = field(compare=False)


@dataclass
class SyncStats:
    """运行时统计。"""
    today_count: int = 0
    last_sync: str = ""  # YYYY-MM-DD HH:MM:SS
    success: int = 0
    failed: int = 0
    skipped: int = 0


class SyncManager:
    """单组同步对的完整生命周期管理器。

    串联 watcher → 队列 → 调度线程 → worker 线程池 → syncer/conflict/state。
    """

    QUEUE_MAXSIZE: int = 10000
    SHUTDOWN_DEFAULT_TIMEOUT: float = 3.0
    PRIORITY_DELETE: int = 0
    PRIORITY_RENAME: int = 1
    PRIORITY_SMALL: int = 2     # < 1 MB
    PRIORITY_MEDIUM: int = 3    # 1MB ~ 100MB
    PRIORITY_LARGE: int = 4     # > 100 MB
    SMALL_THRESHOLD: int = 1 * 1024 * 1024
    MEDIUM_THRESHOLD: int = 100 * 1024 * 1024

    def __init__(
        self,
        config: Config,
        state: SyncState,
        conflict_callback: Optional[Callable[[ConflictInfo], Resolution]] = None,
        status_callback: Optional[Callable[[SyncStats], None]] = None,
    ) -> None:
        """
        Args:
            config: 配置实例（已 load）
            state: 状态实例（已 load）
            conflict_callback: 用户冲突决策回调（GUI 弹窗）；None 时走 timestamp
            status_callback: 状态变更通知（每次任务完成）
        """

    # 生命周期
    def start(self) -> None:
        """启动调度线程和 worker 线程池。

        Raises: RuntimeError: 重复 start
        """

    def shutdown(self, timeout: float = SHUTDOWN_DEFAULT_TIMEOUT) -> None:
        """优雅关闭。

        步骤：
        1. 停所有 watcher（不再接事件）
        2. 设置 stop_flag
        3. 等 executor.shutdown(wait=True, timeout=timeout)
        4. 强制 state.save()
        重复 shutdown 是空操作。
        """

    def recover(self) -> None:
        """从 state 恢复未完成任务。

        遍历所有 pair 的 in_progress 项，将其重新入队（保留 offset）。
        """

    # 同步对管理
    def add_pair(self, folder_a: Path, folder_b: Path) -> str:
        """添加同步对。

        若 state 中无该 pair → 新建，初始触发首次同步（异步执行）。
        若已存在 → 复用并启动两侧 watcher。
        Returns: pair_id（用 folder_a 和 folder_b 路径生成的稳定标识）
        Raises: ValueError: folder 不存在
        """

    def remove_pair(self, pair_id: str) -> None:
        """移除同步对：停 watcher，从 state 删除。pair 不存在是空操作。"""

    def get_pairs(self) -> list[SyncPair]:
        """返回当前所有同步对（拷贝，调用方修改不影响内部状态）。"""

    # 控制
    def pause_all(self) -> None:
        """暂停所有 watcher，新事件不再入队。"""

    def resume_all(self) -> None:
        """恢复所有 watcher。"""

    def trigger_manual_sync(self, pair_id: str) -> None:
        """手动触发一次全量比对同步（用于 sync.mode=manual 模式）。

        Raises: KeyError: pair_id 不存在
        """

    def is_running(self) -> bool:
        """调度线程是否在运行。"""

    # 状态
    def get_stats(self) -> SyncStats:
        """获取运行时统计快照。"""
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 内部结构 | pairs dict + watchers dict + PriorityQueue + ThreadPoolExecutor + 调度 Thread + stop_flag | 经典生产-消费模型 | watchers 是 (a_watcher, b_watcher) 元组 |
| 队列入队策略 | `put_nowait` 捕获 `queue.Full` → 丢事件 + 记 WARNING | 避免 watcher 线程被反压卡死 | 后续步骤 5.x 加目录扫描兜底 |
| SyncTask 排序 | `@dataclass(order=True)` + `priority` + `seq` 字段；其他字段 `compare=False` | PriorityQueue 需要可比较；FileEvent 不可比较 | seq 用 `itertools.count()` 全局递增 |
| worker 数量 | `ThreadPoolExecutor(max_workers=config.get('sync.max_concurrent_copies', 2))` | 配置驱动 | 默认 2，避免占满 IO |
| watcher pause/resume 时机 | 每次任务执行时 pause 目标侧，完成后 sleep(0.5) 再 resume | 防止自己写文件回环触发自己 | 5.3 会用 LoopGuard 替换 |
| 单任务执行流程 | （见下方"单任务执行流程"详述） | dev-steps 已规定 | 每步检查 stop_flag，可中途退出 |
| 首次同步（A∪B） | `add_pair` 内启 `threading.Thread(target=_initial_sync, daemon=True)` | 不能阻塞 add_pair | 完成后 `state.update_pair(initial_sync_done=True)` |
| 优先级判定 | size < 1MB → SMALL；< 100MB → MEDIUM；其余 LARGE；删除/重命名预设 | 先做小文件用户体感好 | event 类型为 deleted/moved 时直接用对应优先级 |
| pair_id 生成 | `hashlib.sha1(f"{a}|{b}".encode()).hexdigest()[:12]` | 稳定且短 | 同一对路径多次 add 应得同一 id |
| sync.mode = manual | 调度线程仍消费队列，但 watcher 默认不 start（add_pair 内判断） | manual 模式只走 trigger_manual_sync | mode 切换后 reload 走 on_change 回调 |
| SyncStats 线程安全 | 内部用一把 lock 保护读写 | get_stats 返回快照 | last_sync 用 now_str() |

### 单任务执行流程

```
1. 取出 SyncTask
2. 查 pair 是否存在且 enabled，否则 skipped
3. pause 目标侧 watcher
4. try:
   a. 根据 event.type 决定操作
      - created/modified: 比 src/dst 元数据 → quick_equal 返回 True → skipped
      - created/modified: dst 不存在或不同 → copy
      - deleted: dst 存在 → delete
      - moved: rename src 到 dest_path
   b. 检查冲突：双方都改过 + size 不同 → 构造 ConflictInfo → resolver.resolve()
   c. 按 Resolution 执行：
      - KEEP_A → A→B 复制
      - KEEP_B → B→A 复制（注：本步骤是单向触发，KEEP_B 在 B 侧事件触发时执行；此处仅记日志 skipped）
      - KEEP_BOTH → 给冲突方加后缀复制
      - SKIP → skipped
   d. 操作前 state.add_in_progress（仅 copy）；完成后 remove_in_progress
   e. 失败：record FailedItem 进 state.pending_failed（重试由后续步骤实现）
5. except: 记 ERROR 日志，stats.failed += 1
6. finally: time.sleep(0.5) → resume 目标侧 watcher
7. 更新 stats（success/failed/skipped/today_count/last_sync）
8. status_callback(stats) 若不为 None
```

## 5. 验收标准

- [ ] `SyncPair`、`SyncTask`、`SyncStats` 三个数据类字段与第 3 节一致
- [ ] `SyncManager` 12 个公共方法 + 9 个类常量
- [ ] 所有公共方法有类型注解 + docstring
- [ ] 重复 start 抛 RuntimeError；重复 shutdown 不抛
- [ ] `add_pair` 对不存在目录抛 ValueError
- [ ] `add_pair` 同一对路径返回相同 pair_id
- [ ] `add_pair` 后两侧 watcher 启动，A 端创建文件 2 秒内 B 端出现
- [ ] A 端删除文件 → B 端被删除
- [ ] A 端重命名 → B 端跟着重命名
- [ ] 首次同步（A∪B）：A 有 a.txt，B 有 b.txt → add_pair 后两边都有
- [ ] `initial_sync_done` 在首次同步完成后写入 state
- [ ] `pause_all` 后新事件不被处理
- [ ] `shutdown(timeout=3)` 在 3 秒内返回；state.json 已保存
- [ ] `recover()` 识别 in_progress 项重新入队
- [ ] `trigger_manual_sync(unknown_id)` 抛 KeyError
- [ ] `is_running()` start 后 True，shutdown 后 False
- [ ] `get_stats()` 返回 SyncStats 拷贝；调用方修改不影响内部
- [ ] 调度线程被 stop_flag 唤醒退出，无残留线程
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行；超 300 行需拆分（建议拆 `manager_executor.py` 放 worker 任务执行逻辑）
- [ ] 无裸 print，无吞异常
- [ ] `pytest tests/integration/test_manager_basic.py -v` 全绿

## 6. 测试要点

集成测试（位于 tests/integration/）：

- basic_sync：A 写 hello.txt，3 秒内 B 收到内容相同的 hello.txt
- delete_propagates：A 删 x.txt，B 端 x.txt 也消失
- rename_propagates：A 把 x.txt 改名为 y.txt，B 端跟着改
- initial_union：A 有 a.txt、B 有 b.txt，add_pair 后等 5 秒，两边都有 a+b
- pair_id_stable：同一对 (folder_a, folder_b) 两次 add 返回相同 id
- pair_id_invalid：folder 不存在 → ValueError
- pause_resume：pause_all 后写文件 → 不同步；resume_all 后再写 → 同步
- shutdown_clean：shutdown 后 is_running() == False，无残留线程
- shutdown_saves_state：复制大文件中 shutdown，state.json 中 in_progress 非空且 offset > 0
- recover_requeues：手动构造 state（in_progress 一项），调 recover() 后队列含一个任务
- manual_mode：config sync.mode=manual，写文件不触发同步；trigger_manual_sync 后才同步
- conflict_timestamp：双方都改同一文件，A 较新 → 最终 B 端内容等于 A
- stats_updated：完成 1 次成功同步后 get_stats().success >= 1，last_sync 非空

注意：
- 集成测试必须 `mgr.shutdown()` 兜底（用 try/finally 或 fixture）防止残留线程
- 文件系统事件异步，等待用 polling 函数 `wait_until(predicate, timeout=5)`，不要 sleep 死等
- 测试间用独立 tmp_path，避免污染

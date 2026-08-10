# 阶段五：健壮性与性能

> 7 个步骤，目标：让程序在十万文件、几十 GB、移动硬盘等极限场景下稳定运行不崩溃不卡死。

---

## 步骤 5.1 — IO 优先级与并发控制

### ① 目标
同步过程不影响用户日常操作（不卡电脑），通过降低 IO 优先级 + 限制并发数实现。

### ② 前置依赖
2.4、2.5、2.9。

### ③ 产出物

`src/utils/system.py`：

```python
def set_low_priority_io() -> None:
    """将当前进程设为后台 IO 优先级"""

def restore_normal_priority() -> None:
    """恢复正常优先级"""

@contextmanager
def low_priority_context():
    """with 块内降低 IO 优先级，退出恢复"""
```

`src/manager.py`（修改）：
- 调度循环开始时进入 `low_priority_context`
- 队列空时退出（恢复正常优先级，不影响用户其他操作）

### ④ 实现要点

**Windows API**：
```python
import ctypes

PROCESS_MODE_BACKGROUND_BEGIN = 0x00100000
PROCESS_MODE_BACKGROUND_END = 0x00200000

def set_low_priority_io():
    h = ctypes.windll.kernel32.GetCurrentProcess()
    ctypes.windll.kernel32.SetPriorityClass(h, PROCESS_MODE_BACKGROUND_BEGIN)

def restore_normal_priority():
    h = ctypes.windll.kernel32.GetCurrentProcess()
    ctypes.windll.kernel32.SetPriorityClass(h, PROCESS_MODE_BACKGROUND_END)
```

**注意**：`PROCESS_MODE_BACKGROUND_BEGIN` 必须由进程自己调用（不能跨进程），且只影响 IO 优先级，不影响 CPU 优先级。CPU 优先级降低用 `BELOW_NORMAL_PRIORITY_CLASS`，但本项目不做（避免界面卡顿）。

**并发控制**：`SyncManager.__init__` 中：
```python
max_workers = config.get("sync.max_concurrent_copies", 2)
self.executor = ThreadPoolExecutor(max_workers=max_workers)
```

**自适应降速**（移动硬盘场景）：
```python
def _adaptive_throttle(self, target_path: Path):
    """如果目标在慢速磁盘上，进一步降低并发"""
    if self._is_slow_disk(target_path):
        return min(self.max_workers, 1)  # USB 上同时只复制一个
    return self.max_workers

def _is_slow_disk(self, path: Path) -> bool:
    # 通过测试 1KB 写入耗时判断
    # 缓存判断结果，每 5 分钟重测一次
    ...
```

### ⑤ 验收标准
- [ ] 同步大文件期间，前台软件（如浏览器、IDE）操作流畅，无明显卡顿
- [ ] 任务管理器中"镜合"进程的 IO 优先级显示为"低"或"非常低"
- [ ] 同时复制文件数不超过配置（默认 2）
- [ ] 复制 USB 移动硬盘时，自动降为单线程
- [ ] 队列空时（空闲）IO 优先级恢复正常（虽然空闲也无所谓）
- [ ] CPU 占用率在大文件复制时 < 30%

### ⑥ 验证方法

手动测试：
1. 准备 10GB 文件让程序同步
2. 同时打开浏览器、VS Code 等
3. 主观感受：是否卡顿
4. 任务管理器观察：进程的 IO 读写速度（应明显低于直接 `xcopy` 的速度，但用户操作流畅）

性能测试 `tests/perf/test_io_priority.py`：

```python
def test_user_operation_during_sync():
    # 启动后台同步 5GB 文件
    # 同时执行 1000 次小文件读写（模拟用户操作）
    # 验证小文件操作平均延迟 < 100ms
    ...
```

### ⑦ 风险与注意
- 后台 IO 优先级在某些机械硬盘上可能让同步速度过慢（10MB/s 以下），用户感觉"不动"，需要在悬浮窗显示进度避免误以为卡死
- `SetPriorityClass` 不是线程级别，是进程级别，整个程序受影响
- 慢盘检测的 1KB 写入测试不能太频繁（5 分钟一次足够）
- 不要降低 CPU 优先级，会让 GUI 和监控线程也变慢

---

## 步骤 5.2 — 事件去抖动与爆发检测

### ① 目标
处理大量事件涌入（解压、批量粘贴）的场景，避免事件队列爆炸、避免重复同步同一文件。

### ② 前置依赖
2.7（FolderWatcher）、2.9（manager）。

### ③ 产出物

`src/core/watcher.py`（扩展）：

```python
class DebounceFilter:
    """合并 1 秒窗口内同一文件的多次事件"""
    def __init__(self, window_seconds: float = 1.0,
                 flush_callback: Callable[[list[FileEvent]], None] = None): ...
    def feed(self, event: FileEvent) -> None: ...
    def flush(self) -> None: ...

class EventBurstDetector:
    """检测短时间内同一目录下事件爆发"""
    def __init__(self, threshold: int = 100, window: float = 1.0): ...
    def feed(self, event: FileEvent) -> bool:
        """返回 True 表示进入爆发模式，应改为目录级扫描"""
    def reset(self, dir_path: Path) -> None: ...
```

`src/manager.py`（扩展）：
- 接入 DebounceFilter 和 EventBurstDetector
- 爆发模式触发时：丢弃个别事件，提交一个 `directory_scan` 任务（全量比对该目录）

### ④ 实现要点

**DebounceFilter 实现**：
```python
class DebounceFilter:
    def __init__(self, window_seconds, flush_callback):
        self.window = window_seconds
        self.flush_cb = flush_callback
        self._pending: dict[Path, FileEvent] = {}  # 同一路径只保留最新事件
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
    
    def feed(self, event):
        with self._lock:
            # 同一路径以最新事件为准
            self._pending[event.src_path] = event
            # 重置计时器
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(self.window, self._do_flush)
            self._timer.start()
    
    def _do_flush(self):
        with self._lock:
            events = list(self._pending.values())
            self._pending.clear()
            self._timer = None
        if events:
            self.flush_cb(events)
```

**EventBurstDetector 实现**：
```python
class EventBurstDetector:
    def __init__(self, threshold, window):
        self.threshold = threshold
        self.window = window
        self._counters: dict[Path, deque[float]] = defaultdict(deque)
    
    def feed(self, event):
        dir_path = event.src_path.parent
        now = time.time()
        q = self._counters[dir_path]
        # 移除窗口外的旧事件
        while q and now - q[0] > self.window:
            q.popleft()
        q.append(now)
        return len(q) >= self.threshold
```

**事件序列特殊处理**：
- `created` + 立刻 `modified`（写入文件的双事件）→ 合并为单个 `modified`
- `moved`（重命名）→ 不合并，单独处理
- 大量 `created` 涌入 → 触发爆发检测

**重复事件去重**：用 path 作为 key，dict 自动去重（最新覆盖旧的）

### ⑤ 验收标准
- [ ] 用文本编辑器保存文件触发的多个事件（create+modify）合并为一个
- [ ] 1 秒内同一文件 100 次修改只产生 1 个同步任务
- [ ] 解压一个含 1000 文件的压缩包，触发爆发检测，改为目录级扫描
- [ ] 爆发模式下事件队列不爆满
- [ ] DebounceFilter 退出时 flush 残留事件，不丢失

### ⑥ 验证方法

```python
def test_debounce_merges_same_path():
    events = []
    df = DebounceFilter(0.5, lambda evs: events.extend(evs))
    
    p = Path("/tmp/x.txt")
    for _ in range(10):
        df.feed(FileEvent("modified", p, None, False, time.time(), "A"))
        time.sleep(0.05)
    
    time.sleep(1)
    assert len(events) == 1  # 合并为 1 个

def test_burst_detection():
    bd = EventBurstDetector(threshold=10, window=1.0)
    p = Path("/tmp/dir")
    
    # 1 秒内 9 个事件，不触发
    for i in range(9):
        e = FileEvent("created", p / f"file{i}", None, False, time.time(), "A")
        assert not bd.feed(e)
    
    # 第 10 个触发
    e = FileEvent("created", p / "file10", None, False, time.time(), "A")
    assert bd.feed(e)
```

### ⑦ 风险与注意
- DebounceFilter 的 timer 在程序退出时要 cancel，否则线程残留
- 删除事件不能合并：连续删除多个文件每个都要处理（不像修改可以"以最新为准"）
- 爆发检测的窗口和阈值需要根据实际测试调整（默认 1秒/100事件 是经验值）
- 目录级扫描比单事件慢，但比处理 1000 个事件快很多

---

## 步骤 5.3 — 回环检测（LoopGuard）

### ① 目标
防止"A 同步到 B → B 端 watcher 触发 → 又同步回 A"的死循环。

### ② 前置依赖
2.9。

### ③ 产出物

`src/core/loop_guard.py`：

```python
class LoopGuard:
    """记录"自己刚刚同步产生的"事件，过滤掉这些事件的回声"""
    
    def __init__(self, ttl_seconds: float = 5.0): ...
    def mark(self, path: Path) -> None:
        """同步前调用，标记目标路径"""
    def is_loop(self, path: Path) -> bool:
        """判断该事件是否是同步回声"""
    def clear_expired(self) -> None: ...
```

`src/manager.py`（修改 `_execute_task`）：
- 同步前 `loop_guard.mark(target_path)`
- 同步后等 0.5 秒（让 watcher 事件传播完）
- watcher 回调中先 `if loop_guard.is_loop(...): return`

### ④ 实现要点

```python
class LoopGuard:
    def __init__(self, ttl_seconds=5.0):
        self.ttl = ttl_seconds
        self._marks: dict[Path, float] = {}
        self._lock = threading.Lock()
    
    def mark(self, path: Path):
        with self._lock:
            self._marks[path.resolve()] = time.time()
    
    def is_loop(self, path: Path) -> bool:
        key = path.resolve()
        with self._lock:
            if key in self._marks:
                if time.time() - self._marks[key] < self.ttl:
                    return True
                del self._marks[key]
            return False
    
    def clear_expired(self):
        """定期清理过期标记，避免内存膨胀"""
        with self._lock:
            now = time.time()
            self._marks = {
                p: t for p, t in self._marks.items()
                if now - t < self.ttl
            }
```

**双重保险**（与 watcher.pause 配合）：
1. 同步前 `mark` + 暂停目标侧 watcher
2. 同步执行
3. 同步后 sleep 0.5 秒
4. 恢复 watcher
5. 仍可能有事件漏过来 → LoopGuard 兜底过滤

**过期清理**：每分钟由调度线程调用 `clear_expired()` 一次

### ⑤ 验收标准
- [ ] A 端创建文件，B 端同步出现，但 B 端的 watcher 事件不再回流到 A 端
- [ ] 5 秒后 mark 过期，B 端再修改同名文件能正常同步回 A
- [ ] 多 worker 并发同步时 mark 不丢失（线程安全）
- [ ] 长时间运行后 _marks 大小稳定（不内存泄漏）

### ⑥ 验证方法

```python
def test_loop_guard_basic():
    lg = LoopGuard(ttl_seconds=2)
    p = Path("/tmp/x.txt")
    lg.mark(p)
    assert lg.is_loop(p)
    time.sleep(2.1)
    assert not lg.is_loop(p)

def test_no_loop_in_real_sync():
    # 集成测试：A 创建文件 → 验证 B 收到一次事件后不再有回流
    ...
```

### ⑦ 风险与注意
- TTL 不能太短（< 1 秒）：watcher 事件传播延迟可能大于 TTL 导致漏过
- TTL 不能太长（> 10 秒）：用户在这个窗口内手动改了同步过来的文件会被吞
- Path.resolve() 在 USB 拔出时会报错，需要 try/except
- 路径大小写：Windows 不区分，但 Path.resolve() 会保留原大小写，比对前统一 lower 或用 `os.path.normcase`

---

## 步骤 5.4 — 启动恢复（断点续传 + 离线差异）

### ① 目标
程序启动时自动处理：上次未完成的复制、上次失败的重试、程序未运行期间发生的差异。

### ② 前置依赖
2.5、2.8、2.9、4.4。

### ③ 产出物

`src/manager.py`（扩展 `recover` 方法）：

```python
class SyncManager:
    def recover(self) -> None:
        """启动恢复流程，详见实现要点"""
    
    def _recover_in_progress(self, pair: SyncPair) -> None: ...
    def _recover_pending_failed(self, pair: SyncPair) -> None: ...
    def _recover_offline_diff(self, pair: SyncPair) -> None: ...
```

### ④ 实现要点

**总流程**：
```python
def recover(self):
    sync_logger.info("启动恢复开始")
    for pair_id, pair_state in self.state.iter_pairs():
        pair = self.pairs.get(pair_id)
        if not pair or not pair.enabled:
            continue
        
        # 1. 处理 in_progress（断点续传）
        self._recover_in_progress(pair)
        
        # 2. 处理 pending_failed（重试队列恢复）
        self._recover_pending_failed(pair)
        
        # 3. 全量比对补齐离线差异
        self._recover_offline_diff(pair)
    sync_logger.info("启动恢复完成")
```

**1. 断点续传恢复**：
```python
def _recover_in_progress(self, pair):
    items = self.state.get_pair(pair.id).in_progress
    for item in items:
        tmp = Path(item.tmp)
        src = Path(item.src)
        
        if not src.exists():
            # 源文件已被删除，清理 tmp
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            self.state.remove_in_progress(pair.id, str(src))
            continue
        
        if not tmp.exists():
            # tmp 不存在，从头复制
            self._submit_copy(pair, src, Path(item.dst))
            continue
        
        # tmp 存在，校验 size
        if tmp.stat().st_size > src.stat().st_size:
            # 残留无效，删除重来
            tmp.unlink()
            self._submit_copy(pair, src, Path(item.dst))
        else:
            # 从断点续传
            self._submit_resume(pair, src, Path(item.dst), tmp.stat().st_size)
```

**2. 失败队列恢复**：
```python
def _recover_pending_failed(self, pair):
    items = self.state.get_pair(pair.id).pending_failed
    for item in items:
        # 重新提交到 RetryQueue
        self.retry_queue.add(
            pair.id, Path(item.src), Path(item.dst),
            item.operation,
            Exception(item.last_error))
```

**3. 离线差异补齐**：
```python
def _recover_offline_diff(self, pair):
    # 在后台线程执行（启动不阻塞）
    def _scan_and_diff():
        scanner_a = FolderScanner(pair.folder_a, self.exclude_filter)
        scanner_b = FolderScanner(pair.folder_b, self.exclude_filter)
        meta_a = scanner_a.scan()
        meta_b = scanner_b.scan()
        diff = Comparator.diff(meta_a, meta_b)
        
        # 用合集模式补齐
        for rel in diff.only_in_a:
            self._submit_copy(pair, pair.folder_a / rel, pair.folder_b / rel)
        for rel in diff.only_in_b:
            self._submit_copy(pair, pair.folder_b / rel, pair.folder_a / rel)
        for rel, ma, mb in diff.both_diff:
            # 时间戳新的覆盖旧的
            ...
        
        sync_logger.info(f"[{pair.id}] 离线差异补齐：only_a={len(diff.only_in_a)}, "
                         f"only_b={len(diff.only_in_b)}, diff={len(diff.both_diff)}")
    
    threading.Thread(target=_scan_and_diff, daemon=True).start()
```

### ⑤ 验收标准
- [ ] 大文件复制中途 kill 进程，重启后从 .镜合tmp 偏移继续
- [ ] tmp 偏移异常（> src）时自动清理重来
- [ ] 上次失败的文件重启后进入 RetryQueue
- [ ] 程序未运行期间 A 端新增的文件，启动后被同步到 B
- [ ] 程序未运行期间 B 端删除的文件，启动后从 A 也删除（合集模式时不删，A→B 模式删）
- [ ] 启动恢复在后台进行，不阻塞 GUI 启动
- [ ] 恢复期间托盘 tooltip 显示"正在恢复..."
- [ ] 多 pair 并行恢复

### ⑥ 验证方法

```python
def test_resume_after_kill():
    # 1. 配置 pair，复制 1GB 文件
    # 2. 复制到一半时 kill -9 进程
    # 3. 检查 .镜合tmp 存在，sync_state 中有 in_progress 记录
    # 4. 重启程序
    # 5. 等待恢复完成
    # 6. 验证目标文件完整、内容正确

def test_offline_changes():
    # 1. 程序运行中同步 A、B 内容一致
    # 2. 关闭程序
    # 3. 在 A 中创建 new1.txt，在 B 中删除 old1.txt
    # 4. 启动程序
    # 5. 等待恢复完成
    # 6. 验证 B 中出现 new1.txt，A 中 old1.txt 状态符合策略
```

### ⑦ 风险与注意
- 离线差异补齐用合集模式（不删除任何一边），用户首次同步时已经选过策略，启动恢复不再问
- 恢复期间用户操作（手动同步、暂停）应被允许，恢复任务应可暂停
- 大量恢复任务同时入队列可能撑爆队列（10000 上限），用 `put` 阻塞而非 `put_nowait`
- 第一次恢复可能很慢（十万文件 5 分钟），UI 必须给出反馈

---

## 步骤 5.5 — 长路径与特殊字符测试

### ① 目标
验证程序在 Windows 各种路径边界情况下都能正常工作。

### ② 前置依赖
全阶段二+三完成。

### ③ 产出物

`tests/integration/test_path_edge_cases.py`

### ④ 实现要点

**测试矩阵**：

| 场景 | 测试用例 |
|------|----------|
| 长路径 | 路径深度 261、500、1000、4000 字符 |
| 中文 | `D:\工作\项目\报告.xlsx` |
| 特殊字符 | 含空格、`#`、`&`、`%`、`(`、`)` 的文件名 |
| 连续点 | `a..b.txt`、`...hidden.txt` |
| 末尾点/空格 | `name. ` `name . txt`（Windows 正常会自动去掉，要确认行为） |
| 保留名 | `CON.txt`、`PRN`、`AUX.dat`（应跳过并记 WARNING） |
| Unicode 高位 | emoji 文件名 `😀.txt` |
| 长文件名 | 单个文件名 250 字符（接近上限 255） |
| 隐藏目录 | `.git/`、`$Recycle.Bin/` |
| 软链接 | symlink 文件、symlink 目录 |
| 硬链接 | hardlink（应识别但不特殊处理） |

**示例测试**：
```python
def test_long_path_500(tmp_path):
    deep = tmp_path
    while len(str(deep)) < 500:
        deep = deep / "深层"
    deep.mkdir(parents=True)
    
    src = tmp_path / "src.txt"
    src.write_text("ok")
    dst = deep / "result.txt"
    
    result = Syncer().copy_file(src, dst)
    assert result.success
    assert dst.read_text() == "ok"

def test_emoji_filename(tmp_path):
    src = tmp_path / "😀hello.txt"
    src.write_text("emoji")
    
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir(); b.mkdir()
    src.rename(a / "😀hello.txt")
    
    mgr = SyncManager(...)
    mgr.add_pair(a, b)
    time.sleep(3)
    assert (b / "😀hello.txt").read_text() == "emoji"

def test_reserved_name_skipped(tmp_path):
    # 创建 CON.txt（Windows 实际无法创建，模拟事件）
    # 验证程序识别并跳过，不崩溃
    ...
```

### ⑤ 验收标准
- [ ] 路径深度 4000 字符的文件能正常同步
- [ ] 中文文件名同步无乱码
- [ ] emoji 文件名同步无乱码（Win10+ 支持）
- [ ] 特殊字符不被错误转义
- [ ] Windows 保留名（CON/PRN）的事件被跳过，不导致程序崩溃
- [ ] 软链接同步为软链接，不是文件复制
- [ ] 隐藏目录中的文件正常同步
- [ ] 文件名以点结尾（如 `name.`）的边界情况处理合理（要么跳过要么处理，不能崩）

### ⑥ 验证方法

```cmd
pytest tests/integration/test_path_edge_cases.py -v
```

全部通过即合格。

### ⑦ 风险与注意
- 创建保留名文件需要绕过 Windows 限制（用 `\\?\` 前缀），但本程序作为同步方不需要主动创建，只需对外部产生的事件不崩
- emoji 文件名在 Windows 7 不支持，本项目最低 Win10
- 末尾空格/点的文件 Windows API 默认会去掉，可能导致源和目标看起来不同（哈希一致但路径名差异）
- 软链接创建需要管理员或开发者模式，测试环境要保证

---

## 步骤 5.6 — 大文件与多文件压力测试

### ① 目标
验证程序在十万文件、几十 GB 数据量下稳定运行。

### ② 前置依赖
全阶段二+三完成、5.1+5.2+5.3 优化完成。

### ③ 产出物

`tests/perf/test_large_scale.py`

### ④ 实现要点

**测试场景**：

**场景 1：十万小文件首次同步**
- 准备脚本生成 100,000 个 1KB 文件分布在 1000 个子目录
- 启动同步，记录耗时、内存峰值、CPU 平均
- 目标：< 10 分钟（SSD），峰值内存 < 500MB

**场景 2：单大文件**
- 5GB 单文件同步
- 中途 kill，重启续传
- 目标：续传后文件完整、耗时合理

**场景 3：批量解压**
- 在已配置的同步文件夹中解压一个含 5000 文件的 zip
- 触发事件爆发，验证不卡死、不丢文件
- 目标：所有文件最终同步完成，无错误

**场景 4：并发批量**
- 同时在 A 端：创建 1000 个文件、删除 500 个文件、修改 200 个文件
- 验证最终一致性
- 目标：B 端最终状态与 A 端一致，所有操作日志可追溯

**测试代码示例**：
```python
def test_100k_files(tmp_path, benchmark):
    a = tmp_path / "A"; a.mkdir()
    b = tmp_path / "B"; b.mkdir()
    
    # 生成 10 万小文件
    for i in range(100000):
        sub = a / f"sub_{i // 100:04d}"
        sub.mkdir(exist_ok=True)
        (sub / f"file_{i:06d}.txt").write_bytes(b"x" * 1024)
    
    cfg = Config(...); cfg.load()
    state = SyncState(...); state.load()
    mgr = SyncManager(cfg, state)
    
    start = time.time()
    mgr.start()
    pair_id = mgr.add_pair(a, b)
    
    # 等待首次同步完成
    while not mgr.state.get_pair(pair_id).initial_sync_done:
        time.sleep(5)
    
    elapsed = time.time() - start
    assert elapsed < 600  # 10 分钟内完成
    
    # 验证文件数
    actual = sum(1 for _ in b.rglob("*.txt"))
    assert actual == 100000
```

**性能监控**：用 `psutil` 追踪进程的 CPU、内存、IO 速率，写入 `tests/perf/results.csv` 供分析。

### ⑤ 验收标准
- [ ] 十万小文件首次同步 < 10 分钟（SSD）
- [ ] 5GB 单文件 SSD-SSD 同步速度 > 200MB/s
- [ ] 5GB 单文件 SSD-USB3 同步速度 > 80MB/s
- [ ] 续传后文件完整性校验通过
- [ ] 5000 文件解压场景所有文件最终同步成功
- [ ] 内存峰值 < 500MB
- [ ] 平均 CPU < 30%
- [ ] 全程无未处理异常

### ⑥ 验证方法

```cmd
pytest tests/perf/test_large_scale.py -v --timeout=1800
```

人工查看 `results.csv` 确认性能指标。

### ⑦ 风险与注意
- 测试用例生成大量数据，运行前确保磁盘有 100GB+ 可用空间
- 测试结束清理生成的文件（fixture teardown）
- 性能测试在 CI 上波动大，作为基线参考而非硬性指标
- 中途失败不要直接 abort，要打印当前状态以辅助分析

---

## 步骤 5.7 — 移动硬盘场景测试

### ① 目标
真实移动硬盘场景下验证：拔插、慢速、并发读写、文件系统差异。

### ② 前置依赖
4.3。

### ③ 产出物

`tests/manual/usb_scenarios.md`（手动测试清单）

### ④ 实现要点

**测试用例（必须真实硬件）**：

| 编号 | 场景 | 步骤 | 预期 |
|------|------|------|------|
| U1 | 正常运行 | 配置 A=本地 B=USB，运行 1 小时，A 端持续小修改 | B 端持续同步成功，无错误 |
| U2 | 中途拔出 | 同步大文件中途拔出 USB | 断开通知出现，进程不崩，状态保存 |
| U3 | 立即重插 | U2 后立即插回 | 重连通知，自动续传，文件完整 |
| U4 | 长期断开 | 拔出 1 小时，期间 A 端大量修改 | 重插后自动补齐所有差异 |
| U5 | 跨设备 | 同一 USB 在 A 电脑修改后，插到 B 电脑 | B 电脑启动恢复时检测到差异并补齐 |
| U6 | FAT32 文件系统 | 用 FAT32 格式化的 USB | 单文件 < 4GB 正常，> 4GB 报错并记录 |
| U7 | exFAT 文件系统 | 用 exFAT 的 USB | 大文件正常 |
| U8 | NTFS 文件系统 | 用 NTFS 的 USB | 完整支持（含权限） |
| U9 | 慢速 USB2 | USB2.0 接口的硬盘 | 同步速度自适应降低，不卡死系统 |
| U10 | 多分区 | 多个 USB 同时插入 | 各 pair 独立工作 |
| U11 | 移动 SSD | 高速 USB-C 移动 SSD | 速度接近本地 SSD |

### ⑤ 验收标准

清单中所有用例 pass，特殊情况记录在测试报告中。

### ⑥ 验证方法

按照 `usb_scenarios.md` 逐条手动执行，结果记录在测试报告。

### ⑦ 风险与注意
- FAT32 不支持单文件 > 4GB，遇到时报错（不是程序 bug，是文件系统限制）
- FAT32 mtime 精度只有 2 秒，比对要用容差（已在 2.3 实现）
- exFAT 不支持符号链接
- 拔出 USB 时如果有句柄未关闭，Windows 会报"无法弹出"，本程序应保证拔出前句柄已关
- 真实测试需要不同型号的 USB 设备，覆盖率取决于手头硬件

---

## 阶段五完成标志

- [ ] 7 个步骤全部通过验收
- [ ] 性能测试基线建立
- [ ] 大量场景测试覆盖
- [ ] 程序在 24 小时持续运行测试中无崩溃、无内存泄漏、无性能退化
- [ ] code-map.md 更新：loop_guard、增强后的 watcher、device_monitor 已记录
- [ ] **生产就绪**：可以打包发给真实用户使用了

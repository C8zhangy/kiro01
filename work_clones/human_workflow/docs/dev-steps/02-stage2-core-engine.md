# 阶段二：核心同步引擎

> 10 个步骤，目标：CLI 模式下两个文件夹能完整双向同步，跑通新增/修改/删除/重命名/冲突处理/断点续传全流程。

---

## 步骤 2.1 — 排除过滤器

### ① 目标
判断给定文件路径是否匹配用户配置的排除模式，匹配则跳过同步。

### ② 前置依赖
1.3（读 `config.exclude.patterns`）。

### ③ 产出物

`src/core/filter.py`：

```python
class ExcludeFilter:
    def __init__(self, patterns: list[str]): ...
    def is_excluded(self, file_path: Path, root: Path) -> bool:
        """判断 file_path 相对 root 的相对路径是否匹配任一模式"""
    def update_patterns(self, patterns: list[str]) -> None: ...
```

### ④ 实现要点
- 使用标准库 `fnmatch.fnmatchcase`（Windows 下文件名不区分大小写，统一小写后比对）
- 支持文件级（`*.tmp`）和目录级（`node_modules/`、`__pycache__/`）模式
- 目录级匹配：路径中任一段匹配模式即视为匹配（如 `D:\proj\node_modules\sub\file.js` 匹配 `node_modules/`）
- 路径转为相对路径再匹配（避免绝对路径中的盘符干扰）
- 路径分隔符统一用 `/`（pathlib 的 `as_posix()`）

### ⑤ 验收标准
- [ ] `*.tmp` 匹配 `foo.tmp`，不匹配 `foo.tmpx`
- [ ] `node_modules/` 匹配路径中包含 `node_modules` 目录段的所有文件
- [ ] `~$*` 匹配 Office 临时文件 `~$report.docx`
- [ ] Windows 下大小写不敏感：`Thumbs.db` 匹配 `thumbs.db`
- [ ] 不匹配的文件返回 `False`，匹配的返回 `True`
- [ ] `update_patterns` 后，新模式立即生效

### ⑥ 验证方法

`tests/unit/test_filter.py`：

```python
def test_simple_glob():
    f = ExcludeFilter(["*.tmp"])
    assert f.is_excluded(Path("D:/x/foo.tmp"), Path("D:/x"))
    assert not f.is_excluded(Path("D:/x/foo.txt"), Path("D:/x"))

def test_directory_pattern():
    f = ExcludeFilter(["node_modules/"])
    assert f.is_excluded(Path("D:/proj/node_modules/sub/a.js"), Path("D:/proj"))
    assert not f.is_excluded(Path("D:/proj/src/a.js"), Path("D:/proj"))

def test_case_insensitive():
    f = ExcludeFilter(["Thumbs.db"])
    assert f.is_excluded(Path("D:/x/THUMBS.DB"), Path("D:/x"))

def test_office_temp():
    f = ExcludeFilter(["~$*"])
    assert f.is_excluded(Path("D:/x/~$report.docx"), Path("D:/x"))
```

### ⑦ 风险与注意
- `*.tmp` 在 fnmatch 默认是匹配整个 basename，不会跨目录段
- `node_modules/` 这种目录模式 fnmatch 不直接支持，需要拆分路径段后逐段匹配
- 大小写处理在 Windows/Linux 不一致，本项目仅 Windows 用，统一 lower() 比对即可

---

## 步骤 2.2 — 文件元数据与扫描器

### ① 目标
快速扫描文件夹，输出每个文件的元数据快照（路径、大小、mtime、属性、是否符号链接），供后续比对使用。

### ② 前置依赖
1.2、2.1。

### ③ 产出物

`src/core/comparator.py`（part 1）：

```python
@dataclass(frozen=True, slots=True)
class FileMetadata:
    rel_path: str         # 相对根目录的路径，统一用 / 分隔
    size: int
    mtime: float
    is_dir: bool
    is_symlink: bool
    attributes: int       # Windows 文件属性位

class FolderScanner:
    def __init__(self, root: Path, exclude_filter: ExcludeFilter): ...
    def scan(self) -> dict[str, FileMetadata]:
        """递归扫描，返回 {rel_path: metadata}"""
    def scan_iter(self) -> Iterator[FileMetadata]:
        """流式扫描，适合大目录（避免一次性占内存）"""
```

### ④ 实现要点
- 使用 `os.scandir`（最快，一次系统调用获取元数据）
- 递归用栈而非递归函数（十万级目录避免栈溢出）
- `entry.stat(follow_symlinks=False)` 不追踪链接
- 排除过滤在扫描时就应用（不入结果）
- 每扫 1000 个文件让出 CPU（`time.sleep(0)`），避免占满 IO
- 扫描失败的目录（权限不足）记录 WARNING 但继续
- 元数据用 `@dataclass(frozen=True, slots=True)` 提升性能、减小内存

### ⑤ 验收标准
- [ ] 扫描包含 100 个文件 + 10 个子目录的目录，结果数量准确
- [ ] 隐藏文件被扫描到（属性位含 `FILE_ATTRIBUTE_HIDDEN`）
- [ ] 排除模式生效：`*.tmp` 文件不在结果中
- [ ] 符号链接被识别为 `is_symlink=True`，不追踪目标
- [ ] 权限不足的子目录跳过、记 WARNING，扫描整体不中断
- [ ] 十万文件扫描耗时（SSD）< 30 秒
- [ ] 扫描期间内存占用稳定（流式版本）

### ⑥ 验证方法

```python
def test_scan_basic(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("y")
    
    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    result = scanner.scan()
    assert "a.txt" in result
    assert "sub/b.txt" in result
    assert "sub" in result and result["sub"].is_dir

def test_scan_excluded(tmp_path):
    (tmp_path / "x.tmp").write_text("x")
    (tmp_path / "x.txt").write_text("x")
    scanner = FolderScanner(tmp_path, ExcludeFilter(["*.tmp"]))
    result = scanner.scan()
    assert "x.tmp" not in result
    assert "x.txt" in result

def test_scan_permission_denied(tmp_path):
    # 创建无权限读取的子目录，验证不中断
    ...

def test_scan_large_folder_perf():
    # 临时目录创建 10000 个文件，验证扫描时间 < 5s
    ...
```

### ⑦ 风险与注意
- `os.scandir` 必须用 `with` 否则文件句柄不释放
- `entry.stat()` 在某些 USB 磁盘上慢，能用 `entry.is_dir()` 等不触发 stat 的属性优先用
- 符号链接循环（A → B → A）必须检测，用已访问 inode 集合
- 中文/特殊字符路径在 `os.scandir` 下没问题，但日志输出可能需 `errors='replace'`

---

## 步骤 2.3 — 文件比对与 diff 算法

### ① 目标
对比两侧扫描结果，输出五类差异：仅 A 有 / 仅 B 有 / 两边都有但不同 / 两边都有且相同 / 类型冲突。

### ② 前置依赖
2.2。

### ③ 产出物

`src/core/comparator.py`（part 2）：

```python
@dataclass
class DiffResult:
    only_in_a: list[str]
    only_in_b: list[str]
    both_diff: list[tuple[str, FileMetadata, FileMetadata]]
    both_same: list[str]
    type_conflict: list[str]

class Comparator:
    @staticmethod
    def quick_equal(a: FileMetadata, b: FileMetadata, mtime_tolerance: float = 2.0) -> bool: ...
    
    @staticmethod
    def hash_equal(a_path: Path, b_path: Path, algo: str = "blake2b") -> bool: ...
    
    @staticmethod
    def diff(a_meta: dict[str, FileMetadata],
             b_meta: dict[str, FileMetadata]) -> DiffResult: ...
```

### ④ 实现要点
- `quick_equal`：先比 size，size 不等直接返回 False；再比 mtime，容差 2 秒（FAT32 精度问题）
- `hash_equal`：blake2b（比 md5 快、比 sha256 快），默认不调用，仅在 quick_equal 不可信时显式调用
- `diff` 算法：以两边 keys 的并集遍历，O(N+M)
- type_conflict 例：A 是 `foo` 文件，B 是 `foo/` 目录
- 返回的 `both_diff` 元组带元数据，方便后续直接做冲突解析

### ⑤ 验收标准
- [ ] 两边完全相同时，only_in_* 都为空，both_same 全有
- [ ] A 多 1 个文件 → only_in_a 长度 1
- [ ] 同一文件两边内容不同时间戳不同 → 进 both_diff
- [ ] 同一文件两边 size 相同 mtime 相同 → quick_equal 返回 True，进 both_same
- [ ] mtime 相差 1 秒（容差 2 秒内）→ quick_equal 返回 True
- [ ] mtime 相差 5 秒 → quick_equal 返回 False
- [ ] A 端是文件 B 端是同名目录 → 进 type_conflict

### ⑥ 验证方法

```python
def test_quick_equal_same():
    a = FileMetadata("x", 100, 1000.0, False, False, 0)
    b = FileMetadata("x", 100, 1001.0, False, False, 0)
    assert Comparator.quick_equal(a, b)

def test_quick_equal_size_diff():
    a = FileMetadata("x", 100, 1000.0, False, False, 0)
    b = FileMetadata("x", 200, 1000.0, False, False, 0)
    assert not Comparator.quick_equal(a, b)

def test_diff_full():
    a = {"f1": meta1, "f2": meta2, "f3": meta3a}
    b = {"f2": meta2, "f3": meta3b, "f4": meta4}
    d = Comparator.diff(a, b)
    assert d.only_in_a == ["f1"]
    assert d.only_in_b == ["f4"]
    assert "f3" in [t[0] for t in d.both_diff]
    assert "f2" in d.both_same

def test_type_conflict():
    a = {"x": file_meta}
    b = {"x": dir_meta}
    d = Comparator.diff(a, b)
    assert "x" in d.type_conflict
```

### ⑦ 风险与注意
- mtime 容差不能设太大（漏检真实变更），不能设太小（FAT32/NTFS 精度差异会误报）。2 秒是经验值
- hash 比对必须流式读取（不能一次读 4GB 文件到内存）
- 排序问题：only_in_a 等列表的顺序不保证稳定，测试中比对要用 `sorted()` 或 `set`

---

## 步骤 2.4 — 同步执行器：基础复制/删除

### ① 目标
实现单文件的"复制 / 删除 / 重命名 / 创建目录 / 删除目录"基础操作，原子写入，回收站删除。

### ② 前置依赖
1.2（长路径工具）。

### ③ 产出物

`src/core/syncer.py`（part 1）：

```python
@dataclass
class SyncResult:
    success: bool
    bytes_copied: int = 0
    error: Exception | None = None
    partial: bool = False
    offset: int = 0

class Syncer:
    def __init__(self, delete_strategy: str = "recycle", chunk_size: int = 4 * 1024 * 1024): ...
    
    def copy_file(self, src: Path, dst: Path, stop_flag: Event | None = None) -> SyncResult: ...
    def delete_file(self, path: Path) -> SyncResult: ...
    def rename(self, src: Path, dst: Path) -> SyncResult: ...
    def make_dir(self, path: Path) -> SyncResult: ...
    def remove_dir(self, path: Path, recursive: bool = False) -> SyncResult: ...
```

### ④ 实现要点
- 所有路径调用前先 `to_long_path` 转换
- 复制流程：写 `.镜合tmp` 后缀临时文件 → flush+fsync → `os.replace` 原子替换
- 删除策略：`recycle` 用 `send2trash`，`permanent` 用 `os.unlink`
- 删除目录：`recycle` 模式整个目录扔回收站；`permanent` 模式递归 `shutil.rmtree`
- `stop_flag` 是 `threading.Event`，复制循环每块检查一次，停止时返回 `partial=True`
- 创建父目录：复制前自动 `make_dir(dst.parent)`，避免父目录不存在报错
- 异常封装：所有 OSError/PermissionError 捕获后塞进 `SyncResult.error`，不抛出

### ⑤ 验收标准
- [ ] 复制小文件（1KB），目标位置出现，内容一致
- [ ] 复制大文件（500MB），过程中目标位置只有 `.镜合tmp`，完成后才替换
- [ ] 删除文件后回收站里有该文件（`recycle` 模式）
- [ ] 删除文件后磁盘上没有（`permanent` 模式）
- [ ] 重命名同盘文件（应该是 mv 操作，瞬间完成）
- [ ] 创建嵌套目录 `a/b/c/`（父目录不存在自动创建）
- [ ] `stop_flag.set()` 在复制中触发后，函数立刻返回 `partial=True`，`.镜合tmp` 保留
- [ ] 长路径文件（路径 > 260 字符）能正常复制
- [ ] 文件被占用时返回 `success=False, error=PermissionError`，不抛出

### ⑥ 验证方法

```python
def test_copy_basic(tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("hello")
    dst = tmp_path / "b.txt"
    r = Syncer().copy_file(src, dst)
    assert r.success
    assert dst.read_text() == "hello"

def test_delete_recycle(tmp_path):
    p = tmp_path / "x.txt"
    p.write_text("x")
    r = Syncer(delete_strategy="recycle").delete_file(p)
    assert r.success
    assert not p.exists()

def test_copy_long_path(tmp_path):
    deep = tmp_path
    for i in range(20):
        deep = deep / ("a" * 20)
    deep.mkdir(parents=True)
    src = tmp_path / "src.txt"
    src.write_text("ok")
    dst = deep / "x.txt"
    r = Syncer().copy_file(src, dst)
    assert r.success
    assert dst.read_text() == "ok"

def test_copy_stoppable(tmp_path):
    # 大文件 + stop_flag，验证可中止
    ...
```

### ⑦ 风险与注意
- `os.replace` 是原子操作，但仅在同一卷内。跨卷必须 copy + delete
- `send2trash` 在某些 NTFS 配置下失败（如外挂硬盘没启用回收站），需要兜底永久删除并提示用户
- `.镜合tmp` 后缀必须加入排除规则，防止自己被监控
- 复制完后 `os.fsync(fd.fileno())` 强制刷盘，防止断电丢数据
- Windows 下 `os.unlink` 删只读文件会失败，需要先 `os.chmod` 去掉只读属性

---

## 步骤 2.5 — 同步执行器：分块续传与属性保留

### ① 目标
增强 `copy_file`：支持大文件分块复制、断点续传、Windows 文件属性完整保留。

### ② 前置依赖
2.4。

### ③ 产出物

`src/core/syncer.py`（part 2，扩展）：

```python
class Syncer:
    def copy_file(self, src, dst, stop_flag=None, resume: bool = True) -> SyncResult: ...
    def _copy_metadata(self, src: str, dst: str) -> None: ...
    def _verify(self, src: Path, dst: Path) -> bool: ...
    def copy_symlink(self, src: Path, dst: Path) -> SyncResult: ...
```

### ④ 实现要点
- 检测 `.镜合tmp` 存在 → `start_offset = tmp.size`，从该偏移开始 append
- 校验：tmp 大小不能超过 src 大小，超了说明残留无效，删除重来
- 每块读写后 `time.sleep(0)` 让出 CPU
- 属性保留三步：`shutil.copystat`（mtime+atime+模式）+ `win32api.SetFileAttributes`（隐藏/只读/系统/归档）+ `win32file.SetFileTime`（创建时间）
- 符号链接：`os.symlink(target, dst, target_is_directory=...)`，不读链接内容
- `_verify` 仅做快速校验（size + mtime）

### ⑤ 验收标准
- [ ] 复制 1GB 文件中途 stop_flag 触发，`.镜合tmp` 保留，记录的偏移量正确
- [ ] 第二次调用 `copy_file(resume=True)`，从断点继续，最终文件完整
- [ ] 残留 `.镜合tmp` 大小 > src 时，自动删除重新开始
- [ ] 隐藏文件复制后目标也是隐藏属性
- [ ] 只读文件复制后目标也是只读属性
- [ ] 符号链接复制后目标也是符号链接（指向相同 target）
- [ ] 复制后 `_verify` 返回 True
- [ ] 大文件复制（5GB）期间 CPU 占用 < 30%

### ⑥ 验证方法

```python
def test_resume_basic(tmp_path):
    src = tmp_path / "big.bin"
    src.write_bytes(b"x" * (10 * 1024 * 1024))
    
    stop = threading.Event()
    threading.Timer(0.05, stop.set).start()
    r1 = Syncer().copy_file(src, tmp_path / "dst.bin", stop_flag=stop)
    assert r1.partial
    assert (tmp_path / "dst.bin.镜合tmp").exists()
    
    r2 = Syncer().copy_file(src, tmp_path / "dst.bin", resume=True)
    assert r2.success
    assert (tmp_path / "dst.bin").read_bytes() == src.read_bytes()

def test_attrs_preserved(tmp_path):
    src = tmp_path / "x.txt"
    src.write_text("x")
    win32api.SetFileAttributes(str(src), win32con.FILE_ATTRIBUTE_HIDDEN)
    dst = tmp_path / "y.txt"
    Syncer().copy_file(src, dst)
    attrs = win32api.GetFileAttributes(str(dst))
    assert attrs & win32con.FILE_ATTRIBUTE_HIDDEN

def test_symlink(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("t")
    src_link = tmp_path / "link"
    os.symlink(target, src_link)
    dst_link = tmp_path / "dst_link"
    Syncer().copy_symlink(src_link, dst_link)
    assert dst_link.is_symlink()
```

### ⑦ 风险与注意
- 创建符号链接需要管理员权限或开发者模式，普通用户失败时记 WARNING 跳过
- `win32file.SetFileTime` 需要文件先以 `GENERIC_WRITE` 打开，且不能在文件被锁时调用
- 断点续传偏移量应保存到 sync_state（步骤 2.8），本步骤先内存维护
- `shutil.copystat` 在符号链接上的行为依赖 `follow_symlinks` 参数，要明确指定


---

## 步骤 2.6 — 冲突处理器

### ① 目标
检测两边文件的冲突情况，按"时间戳优先"或"用户选择"策略给出处理决议。

### ② 前置依赖
2.3。

### ③ 产出物

`src/core/conflict.py`：

```python
class Resolution(Enum):
    KEEP_A = "keep_a"
    KEEP_B = "keep_b"
    KEEP_BOTH = "keep_both"
    SKIP = "skip"

@dataclass
class ConflictInfo:
    rel_path: str
    file_a: Path
    file_b: Path
    meta_a: FileMetadata
    meta_b: FileMetadata
    reason: str  # 'both_modified' | 'same_mtime_diff_content' | 'type_conflict'

class ConflictResolver:
    def __init__(self, strategy: str = "timestamp",
                 ask_callback: Callable[[ConflictInfo], Resolution] | None = None): ...
    def resolve(self, conflict: ConflictInfo) -> Resolution: ...
    def set_strategy(self, strategy: str) -> None: ...
```

### ④ 实现要点
- timestamp 策略：`mtime_a > mtime_b → KEEP_A`，反之 KEEP_B；时间戳相等回退到 ask_callback 或 SKIP
- ask 策略：调用 `ask_callback(conflict)` 阻塞等待用户响应
- ask_callback 为 None 时（CLI 测试场景）默认走 timestamp
- type_conflict（一边文件一边目录）必须用户选择
- 冲突日志记录路径、双方 mtime、决议结果

### ⑤ 验收标准
- [ ] timestamp 策略下，A 的 mtime 较新 → 返回 KEEP_A
- [ ] timestamp 策略下，时间戳相同 → 调用 ask_callback；callback 为 None 时返回 SKIP
- [ ] ask 策略下，必定调用 ask_callback
- [ ] type_conflict 时无论什么策略都走 ask_callback
- [ ] `set_strategy("ask")` 后立即生效
- [ ] 冲突解决在 sync.log 有记录

### ⑥ 验证方法

```python
def test_timestamp_a_newer():
    a = FileMetadata("x", 100, 2000.0, False, False, 0)
    b = FileMetadata("x", 100, 1000.0, False, False, 0)
    info = ConflictInfo("x", Path("/a/x"), Path("/b/x"), a, b, "both_modified")
    r = ConflictResolver("timestamp").resolve(info)
    assert r == Resolution.KEEP_A

def test_ask_callback():
    called = []
    def cb(info):
        called.append(info)
        return Resolution.KEEP_BOTH
    info = ConflictInfo(...)
    r = ConflictResolver("ask", ask_callback=cb).resolve(info)
    assert r == Resolution.KEEP_BOTH
    assert len(called) == 1

def test_type_conflict_forces_ask():
    info = ConflictInfo("x", ..., reason="type_conflict")
    cb = lambda info: Resolution.KEEP_A
    r = ConflictResolver("timestamp", ask_callback=cb).resolve(info)
    assert r == Resolution.KEEP_A
```

### ⑦ 风险与注意
- ask_callback 在 GUI 线程运行，worker 线程调用时必须用线程安全的传递机制（queue + Event）
- 用户长时间不响应弹窗时，worker 一直阻塞，需要超时机制（默认 30 分钟超时后走 SKIP）
- KEEP_BOTH 命名规则：冲突方加后缀 `_冲突_YYYYMMDD_HHMMSS`，两边都补全这个文件

---

## 步骤 2.7 — 文件监控器（watchdog 封装）

### ① 目标
封装 watchdog，输出统一的 `FileEvent`，支持暂停/恢复（用于回环防护）。

### ② 前置依赖
2.1。

### ③ 产出物

`src/core/watcher.py`：

```python
@dataclass
class FileEvent:
    type: str  # 'created' | 'modified' | 'deleted' | 'moved'
    src_path: Path
    dest_path: Path | None
    is_directory: bool
    timestamp: float
    source_id: str

class FolderWatcher:
    def __init__(self, root: Path, source_id: str,
                 callback: Callable[[FileEvent], None],
                 exclude_filter: ExcludeFilter): ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...
    def is_paused(self) -> bool: ...
```

### ④ 实现要点
- 内部用 `watchdog.observers.Observer` + 自定义 `FileSystemEventHandler`
- handler 把 watchdog 原生事件转为统一的 `FileEvent`
- `pause` 期间事件直接丢弃（不入队列、不回调）
- 监控的 `root` 路径**不带** `\\?\` 前缀（watchdog 不支持），但生成的 `FileEvent.src_path` 用绝对路径
- 排除过滤在 watcher 内部就做（不浪费下游资源）
- 启动时自动 `recursive=True`
- `stop` 后 `Observer.join(timeout=5)`，超时记 WARNING 强制返回

### ⑤ 验收标准
- [ ] 创建文件触发 `created` 事件
- [ ] 修改文件触发 `modified` 事件
- [ ] 删除文件触发 `deleted` 事件
- [ ] 重命名文件触发 `moved` 事件，dest_path 正确
- [ ] 子目录的事件也能捕获
- [ ] `pause()` 后事件不再回调，`resume()` 后正常
- [ ] 排除模式匹配的事件不回调
- [ ] `stop()` 后线程退出，无残留

### ⑥ 验证方法

```python
def test_watcher_create_event(tmp_path):
    events = []
    w = FolderWatcher(tmp_path, "A", lambda e: events.append(e), ExcludeFilter([]))
    w.start()
    (tmp_path / "x.txt").write_text("x")
    time.sleep(2)
    w.stop()
    assert any(e.type == "created" and e.src_path.name == "x.txt" for e in events)

def test_watcher_pause(tmp_path):
    events = []
    w = FolderWatcher(tmp_path, "A", lambda e: events.append(e), ExcludeFilter([]))
    w.start()
    w.pause()
    (tmp_path / "x.txt").write_text("x")
    time.sleep(2)
    w.stop()
    assert len(events) == 0

def test_watcher_excluded(tmp_path):
    events = []
    w = FolderWatcher(tmp_path, "A", lambda e: events.append(e), ExcludeFilter(["*.tmp"]))
    w.start()
    (tmp_path / "x.tmp").write_text("x")
    (tmp_path / "y.txt").write_text("y")
    time.sleep(2)
    w.stop()
    assert len(events) == 1
    assert events[0].src_path.name == "y.txt"
```

### ⑦ 风险与注意
- watchdog 在网络驱动器上事件可能丢失，本项目仅本地+移动硬盘，文档说明限制
- 大量文件同时变动（如解压）watchdog 会把单次操作拆成多个事件（创建+修改），需要后续步骤的去抖动
- pause 实现用 `threading.Event`，在 handler 里检查；不要直接 stop observer 然后 start，开销太大
- watchdog 4.x 对中文路径处理良好，但日志中要 `repr(path)` 避免编码问题

---

## 步骤 2.8 — 状态持久化

### ① 目标
管理 `sync_state.json` 的读写，记录每个同步对的进行中复制、失败重试、最后扫描时间。

### ② 前置依赖
1.2。

### ③ 产出物

`src/state.py`：

```python
@dataclass
class InProgressItem:
    src: str
    dst: str
    tmp: str
    size: int
    offset: int
    started: str

@dataclass
class FailedItem:
    src: str
    dst: str
    error: str
    retry_count: int
    next_retry: str

@dataclass
class PairState:
    folder_a: str
    folder_b: str
    initial_sync_done: bool
    last_full_scan: str
    in_progress: list[InProgressItem]
    pending_failed: list[FailedItem]

class SyncState:
    def __init__(self, path: Path): ...
    def load(self) -> None: ...
    def save(self) -> None: ...                  # 原子写入
    def save_async(self) -> None: ...            # 节流：10秒内多次合并
    def get_pair(self, pair_id: str) -> PairState | None: ...
    def update_pair(self, pair_id: str, **fields) -> None: ...
    def add_in_progress(self, pair_id: str, item: InProgressItem) -> None: ...
    def remove_in_progress(self, pair_id: str, src: str) -> None: ...
    def update_offset(self, pair_id: str, src: str, offset: int) -> None: ...
```

### ④ 实现要点
- JSON 编码 datetime 用 `YYYY-MM-DD HH:MM:SS` 字符串
- `save` 原子写入：`.tmp` + `os.replace`
- `save_async` 用延迟 timer，10 秒内多次调用只写一次
- 程序退出时强制 `save()`（同步阻塞）
- 读取损坏文件时备份原文件后重置
- 所有 set/update 操作加锁（`threading.RLock`）

### ⑤ 验收标准
- [ ] 首次启动文件不存在，`load()` 后初始化空状态
- [ ] `add_in_progress` 后 `save()`，磁盘文件包含该项
- [ ] `update_offset(..., 1024)` 后再 load，offset 值正确
- [ ] 损坏的 JSON 文件被备份，新文件初始化为空
- [ ] 1000 次 `save_async` 调用，磁盘实际写入次数 ≤ 10 次
- [ ] 多线程并发调用 `add_in_progress` 不丢数据

### ⑥ 验证方法

```python
def test_save_load(tmp_path):
    s = SyncState(tmp_path / "state.json")
    s.load()
    s.update_pair("p1", folder_a="D:/a", folder_b="E:/b", initial_sync_done=True)
    s.save()
    
    s2 = SyncState(tmp_path / "state.json")
    s2.load()
    assert s2.get_pair("p1").folder_a == "D:/a"

def test_offset_update(tmp_path):
    s = SyncState(tmp_path / "state.json")
    s.load()
    item = InProgressItem("D:/a/big.zip", "E:/b/big.zip",
                         "E:/b/big.zip.镜合tmp", 1000000, 0, "2025-05-14 10:00:00")
    s.add_in_progress("p1", item)
    s.update_offset("p1", "D:/a/big.zip", 524288)
    s.save()
    
    s2 = SyncState(tmp_path / "state.json")
    s2.load()
    assert s2.get_pair("p1").in_progress[0].offset == 524288

def test_corrupt_recovery(tmp_path):
    (tmp_path / "state.json").write_text("{ not valid json")
    s = SyncState(tmp_path / "state.json")
    s.load()
    assert s.get_pair("anything") is None
    assert any(p.name.startswith("state.json.broken") for p in tmp_path.iterdir())

def test_save_throttled(tmp_path):
    # 100 次 save_async 在 10s 后实际只触发 1 次写盘
    ...
```

### ⑦ 风险与注意
- 节流 timer 要在程序退出前 flush，否则最后状态丢失
- 锁粒度：整个 SyncState 一把锁简单稳妥，细粒度有死锁风险
- JSON 写入的中文路径要 `ensure_ascii=False`
- 跨版本兼容性：通过 `version` 字段识别并迁移

---

## 步骤 2.9 — 同步管理器（调度核心）

### ① 目标
串联 watcher、comparator、syncer、conflict、state，实现单组同步对的完整生命周期。这是项目最复杂的模块。

### ② 前置依赖
2.1 ~ 2.8。

### ③ 产出物

`src/manager.py`：

```python
@dataclass
class SyncPair:
    id: str
    folder_a: Path
    folder_b: Path
    enabled: bool = True
    initial_sync_done: bool = False

@dataclass
class SyncTask:
    pair_id: str
    event: FileEvent
    priority: int

@dataclass
class SyncStats:
    today_count: int = 0
    last_sync: str = ""
    success: int = 0
    failed: int = 0
    skipped: int = 0

class SyncManager:
    def __init__(self, config: Config, state: SyncState,
                 conflict_callback: Callable | None = None,
                 status_callback: Callable | None = None): ...
    
    # 生命周期
    def start(self) -> None: ...
    def shutdown(self, timeout: float = 3.0) -> None: ...
    def recover(self) -> None: ...
    
    # 同步对管理
    def add_pair(self, folder_a: Path, folder_b: Path) -> str: ...
    def remove_pair(self, pair_id: str) -> None: ...
    def get_pairs(self) -> list[SyncPair]: ...
    
    # 控制
    def pause_all(self) -> None: ...
    def resume_all(self) -> None: ...
    def trigger_manual_sync(self, pair_id: str) -> None: ...
    def is_running(self) -> bool: ...
    
    # 状态
    def get_stats(self) -> SyncStats: ...
```

### ④ 实现要点

**核心结构**：
```
SyncManager
├── pairs: dict[str, SyncPair]
├── watchers: dict[str, tuple[FolderWatcher, FolderWatcher]]
├── event_queue: PriorityQueue(maxsize=10000)
├── executor: ThreadPoolExecutor(max_workers=2)
├── state: SyncState
├── conflict_resolver: ConflictResolver
├── syncer: Syncer
├── _scheduler_thread: Thread
└── _stop_flag: Event
```

**调度循环**：
```python
while not self._stop_flag.is_set():
    try:
        task = self.event_queue.get(timeout=1)
    except Empty:
        continue
    self.executor.submit(self._execute_task, task)
```

**单任务执行流程**：
```
1. 检查 pair 是否启用
2. 暂停目标侧 watcher
3. 比对源和目标元数据 → 决定操作（copy/delete/skip/conflict）
4. 检查 stop_flag
5. 执行：
   - copy: syncer.copy_file，记录 in_progress
   - delete: syncer.delete_file
   - rename: syncer.rename
   - conflict: conflict_resolver.resolve → 按 Resolution 执行
6. 状态更新
7. 统计 + 通知 status_callback
8. time.sleep(0.5) 等 watcher 事件传播
9. 恢复目标侧 watcher
```

**优先级**：删除 0、重命名 1、小文件 2、中文件 3、大文件 4

**首次同步**：`add_pair` 时若 `initial_sync_done=False`，触发首次同步（默认 A∪B 模式，3.6 接入弹窗）

### ⑤ 验收标准
- [ ] `add_pair` 后两个 watcher 启动，磁盘事件能进队列
- [ ] A 端创建文件，2 秒内 B 端出现该文件
- [ ] A 端删除文件，B 端也被删除
- [ ] A 端重命名文件，B 端跟着重命名
- [ ] 首次同步（A∪B 模式）后两边内容一致
- [ ] 同时 A、B 都改了同一文件（冲突），按时间戳策略解决
- [ ] `pause_all` 后新事件不被处理
- [ ] `shutdown(timeout=3)` 在 3 秒内返回，未完成的复制保存进度
- [ ] `recover()` 能识别上次未完成的 `.镜合tmp` 并续传

### ⑥ 验证方法

集成测试 `tests/integration/test_manager_basic.py`：

```python
def test_basic_sync(tmp_path):
    a = tmp_path / "A"; a.mkdir()
    b = tmp_path / "B"; b.mkdir()
    
    cfg = Config(tmp_path / "cfg.toml"); cfg.load()
    state = SyncState(tmp_path / "state.json"); state.load()
    mgr = SyncManager(cfg, state)
    mgr.start()
    pair_id = mgr.add_pair(a, b)
    time.sleep(1)
    
    (a / "hello.txt").write_text("world")
    time.sleep(3)
    
    assert (b / "hello.txt").read_text() == "world"
    mgr.shutdown()

def test_delete_propagates(tmp_path):
    # A 删除文件 → B 也删除
    ...

def test_initial_union(tmp_path):
    # A 有 file1，B 有 file2，首次同步后两边都有 file1+file2
    ...

def test_shutdown_during_copy(tmp_path):
    # 复制大文件中途 shutdown，检查 sync_state 保存了进度
    ...
```

### ⑦ 风险与注意
- 队列满时 `put` 默认阻塞，会卡住 watcher 线程；本项目应改为 `put_nowait`，捕获 `queue.Full` 后丢事件并触发目录级扫描（阶段五加）
- `shutdown` 必须先停 watcher（不再接事件），再清空队列，最后等 worker
- 多个 worker 同时同步同一文件会冲突，需要"正在同步"集合去重（阶段五完善）
- 首次同步可能几分钟（十万文件），不能阻塞 `add_pair`，要异步执行

---

## 步骤 2.10 — 端到端集成验证（CLI）

### ① 目标
不通过 GUI，仅用 CLI 跑一遍完整双向同步，验证阶段二所有模块协作正确。

### ② 前置依赖
2.1 ~ 2.9。

### ③ 产出物

`tests/integration/cli_smoke.py`：

```python
"""
CLI 烟雾测试：
1. 创建两个临时文件夹 A、B
2. 启动 SyncManager
3. 在 A 中执行各种操作（创建/修改/删除/重命名/嵌套目录）
4. 验证 B 同步跟进
5. 反向操作（B 改 A 跟）
6. 模拟冲突场景
7. 模拟中断恢复
"""
```

### ④ 实现要点
- 不依赖 pytest，直接 `python tests/integration/cli_smoke.py` 跑
- 步骤间 `time.sleep(3)` 等待事件传播
- 每步打印操作描述 + 验证结果（pass/fail）
- 最后输出统计：总用例数、通过、失败
- 失败的用例打印详细日志

### ⑤ 验收标准

烟雾测试覆盖：
- [ ] 创建文件 → 同步
- [ ] 修改文件内容 → 同步
- [ ] 删除文件 → 同步删除
- [ ] 重命名文件 → 同步重命名
- [ ] 创建嵌套子目录 → 同步
- [ ] 在子目录里创建文件 → 同步
- [ ] 删除子目录（含内容）→ 同步
- [ ] 隐藏文件 → 同步且属性保留
- [ ] 大文件（100MB）→ 同步完整
- [ ] 中文文件名 → 同步无乱码
- [ ] 长路径文件 → 同步成功
- [ ] 冲突场景（A、B 同时改同一文件）→ 时间戳策略解决
- [ ] 复制中途 SIGINT，重启后从断点继续
- [ ] 排除规则生效（创建 `.tmp` 文件不同步）

### ⑥ 验证方法
```cmd
python tests/integration/cli_smoke.py
```

预期输出：
```
[1/14] 创建文件 ... PASS
[2/14] 修改文件 ... PASS
...
[14/14] 排除规则 ... PASS

总计：14 通过，0 失败
```

### ⑦ 风险与注意
- 临时文件夹用 `tempfile.mkdtemp`，测试结束后清理
- 测试前必须 `clean_app_data()`（删除 `%APPDATA%\镜合\`），避免上次残留干扰
- 大文件测试不要 push 到仓库（git 忽略）
- 时间敏感的测试（需要 sleep）在 CI 上可能因机器性能波动失败，sleep 时长留 2 倍冗余

---

## 阶段二完成标志

- [ ] 10 个步骤全部通过验收
- [ ] 单元测试 `pytest tests/unit/ -v` 全绿
- [ ] CLI 烟雾测试 14 项全过
- [ ] code-map.md 更新：核心层 5 个模块 + manager + state 已记录职责和数据流
- [ ] 已实现技术方案的 80%+，**M1 里程碑达成**：两个文件夹能在 CLI 模式下双向实时同步

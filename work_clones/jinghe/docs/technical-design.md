# 镜合 (FileToFile) 技术方案

> 创建时间：2025-05-14 00:00:00
> 版本：v1.0
> 配套文档：implementation-plan.md（执行方案）

---

## 一、技术选型

### 1.1 运行环境

| 项 | 选择 | 版本要求 |
|----|------|---------|
| 操作系统 | Windows 10 / 11 | x64 |
| Python | CPython | 3.11+ |
| 打包工具 | PyInstaller | 6.6+ |

### 1.2 第三方依赖

| 库 | 版本 | 用途 | 选择理由 |
|----|------|------|---------|
| watchdog | 4.0.0 | 文件系统事件监控 | 业界标准、跨平台、事件驱动、API稳定 |
| Pillow | 10.3.0 | 图标/动画图像处理 | 动效悬浮窗加载帧动画 |
| send2trash | 1.8.2 | 安全删除（回收站） | 跨平台、零配置 |
| pywin32 | 306 | Windows API 调用 | 托盘图标(Shell_NotifyIcon)、长路径、文件属性、注册表、设备检测 |
| pytest | 8.2.0 | 测试框架（开发依赖） | 标准选择 |
| pyinstaller | 6.6.0 | exe 打包（开发依赖） | 单文件模式成熟 |

### 1.3 标准库使用

| 模块 | 用途 |
|------|------|
| tkinter | 悬浮窗 + 弹窗 GUI |
| tomllib / tomli_w | TOML 配置读写（写用第三方 tomli_w） |
| logging | 日志系统（含 RotatingFileHandler） |
| threading / queue | 多线程同步 + 事件队列 |
| pathlib | 路径处理 |
| shutil | 文件复制基础（封装后使用） |
| hashlib | 文件哈希校验（仅可选） |
| winreg | 注册表（开机自启） |
| ctypes | 调用 Windows API（长路径、低优先级 IO） |
| concurrent.futures | 线程池 |

> tomli_w 也是开发依赖（写 TOML 用），添加到 requirements.txt。

---

## 二、整体架构

### 2.1 进程/线程模型

```
主进程
├── 主线程（pystray 事件循环）
│   ├── 托盘图标渲染
│   ├── 右键菜单回调
│   └── 双击事件分发
│
├── GUI 线程（tkinter mainloop，按需创建）
│   ├── 悬浮窗（双击触发，独立 mainloop）
│   └── 弹窗（模态/非模态，独立 mainloop）
│
├── 调度线程（SyncManager 主循环）
│   ├── 消费事件队列
│   ├── 任务派发到工作线程池
│   ├── 状态持久化（sync_state.json）
│   └── 移动设备探测
│
├── 监控线程组（每个同步对一对，由 watchdog 管理）
│   ├── 文件夹A观察者
│   └── 文件夹B观察者
│
└── 同步工作线程池（ThreadPoolExecutor，默认 max_workers=2）
    ├── Worker-1（执行复制/删除/重命名）
    └── Worker-2
```

### 2.2 线程间通信

| 通道 | 方向 | 内容 |
|------|------|------|
| `event_queue: queue.PriorityQueue` | 监控线程 → 调度线程 | 文件变更事件 |
| `task_queue: queue.Queue` | 调度线程 → 工作线程池 | 同步任务 |
| `status_queue: queue.Queue` | 工作线程 → 主线程 | 状态更新（用于托盘图标和悬浮窗） |
| `command_queue: queue.Queue` | 主线程 → 调度线程 | 用户操作（暂停/恢复/手动同步等） |

**关键约束**：
- tkinter 不能跨线程操作 UI
- 工作线程更新 UI 必须通过 `status_queue` + `root.after()` 轮询
- pystray 菜单回调直接 put 到 `command_queue`，不在回调里执行重逻辑

### 2.3 数据流

```
文件变更
   │
   ▼
watchdog FileSystemEventHandler
   │ (生成 FileEvent)
   ▼
事件去抖动器（DebounceFilter）
   │ (1秒窗口合并同文件多事件)
   ▼
排除过滤器（ExcludeFilter）
   │ (匹配 glob 模式过滤)
   ▼
回环检测器（LoopGuard）
   │ (跳过自己刚刚同步产生的事件)
   ▼
event_queue（优先级队列）
   │
   ▼
SyncManager 调度循环
   │ (从队列取事件，转换为 SyncTask)
   ▼
task_queue
   │
   ▼
ThreadPoolExecutor.submit()
   │
   ▼
SyncWorker.execute(task)
   │ ┌─→ 比对（mtime+size）
   │ ├─→ 冲突检测
   │ ├─→ 复制/删除/重命名（原子）
   │ └─→ 状态更新 → status_queue
   │
   ▼
sync_state.json 持久化
```



---

## 三、模块详细设计

### 3.1 src/main.py（入口）

**职责**：应用启动、初始化、信号处理、优雅退出

**关键流程**：
```
1. 解析命令行参数（如 --silent 静默启动用于开机自启）
2. 初始化数据目录 %APPDATA%\镜合\
3. 加载配置 config.load()
4. 初始化日志 logger.setup()
5. 创建 SyncManager 实例
6. 调用 SyncManager.recover()  # 启动恢复（处理 .tmp、补齐差异）
7. 启动 SyncManager 调度线程
8. 创建 TrayApp 托盘应用
9. 进入 pystray 事件循环（阻塞）
10. 退出时：停止 SyncManager → 持久化状态 → 关闭日志
```

**异常处理**：
- 顶层 try/except 捕获所有异常，写入 crash.log
- 注册 atexit 钩子确保退出时保存状态

### 3.2 src/config.py（配置管理）

**职责**：TOML 配置读写、默认配置生成、配置变更通知

**核心类**：
```python
class Config:
    """配置管理器，单例模式"""
    
    def __init__(self, config_path: Path):
        self.path = config_path
        self._data: dict = {}
        self._listeners: list[Callable] = []
    
    def load(self) -> None:
        """加载配置，文件不存在则创建默认配置"""
    
    def save(self) -> None:
        """保存配置（原子写入：tmp + replace）"""
    
    def get(self, key: str, default=None):
        """支持点号路径：config.get('sync.mode')"""
    
    def set(self, key: str, value) -> None:
        """设置后自动保存并通知监听者"""
    
    def on_change(self, callback: Callable) -> None:
        """注册配置变更监听器"""
```

**配置文件位置**：`%APPDATA%\镜合\config\app.toml`
**首次启动**：从内嵌默认配置生成

### 3.3 src/logger.py（日志系统）

**职责**：双日志（运行 + 业务）初始化

**关键设计**：
```python
def setup_logging(level: str, log_dir: Path) -> None:
    # 运行日志：app.log，RotatingFileHandler，10MB×5份
    # 业务日志：sync.log，独立 logger 名 "sync"
    # 格式：%(asctime)s | %(name)s | %(levelname)s | %(message)s
    # 日期格式：%Y-%m-%d %H:%M:%S
```

**调用约定**：
- 运行日志：`logger = logging.getLogger(__name__)`
- 业务日志：`sync_logger = logging.getLogger("sync")`

### 3.4 src/core/filter.py（排除过滤器）

**职责**：基于 glob 模式判断文件是否需要排除

**核心类**：
```python
class ExcludeFilter:
    def __init__(self, patterns: list[str]):
        self._patterns = patterns
        self._compiled = [self._compile(p) for p in patterns]
    
    def is_excluded(self, file_path: Path, root: Path) -> bool:
        """判断 file_path 相对 root 的路径是否匹配任一排除模式"""
    
    def update_patterns(self, patterns: list[str]) -> None:
        """配置变更时调用"""
```

**实现要点**：
- 使用 `fnmatch` 标准库
- 支持文件级和目录级模式（如 `node_modules/` 匹配整个目录）
- 路径统一转为相对路径（相对于同步根目录）

### 3.5 src/core/comparator.py（文件比对）

**职责**：判断两个文件是否一致、识别需要同步的差异

**核心类**：
```python
class FileMetadata:
    """文件元数据快照"""
    path: Path
    size: int
    mtime: float       # 修改时间戳（精确到秒）
    is_dir: bool
    is_symlink: bool
    attributes: int    # Windows 文件属性位（隐藏/只读/系统/归档）

class Comparator:
    @staticmethod
    def quick_equal(a: FileMetadata, b: FileMetadata) -> bool:
        """快速比对：size + mtime（容差1秒，应对FAT32精度2秒问题）"""
    
    @staticmethod
    def hash_equal(a: Path, b: Path, algo='blake2b') -> bool:
        """哈希比对（仅在 quick_equal 不可信时调用）"""
    
    def scan_folder(self, root: Path) -> dict[str, FileMetadata]:
        """递归扫描文件夹，返回 {相对路径: 元数据} 字典"""
    
    def diff(self, a_meta: dict, b_meta: dict) -> DiffResult:
        """计算两边差异：A独有/B独有/双方都有但不同/双方都有且相同"""
```

**性能优化**：
- 大文件夹扫描使用 `os.scandir`（比 `os.listdir` + `os.stat` 快 3~5 倍）
- 十万文件场景下扫描分块进行，每 1000 个文件让出 CPU
- 扫描结果缓存到 `%APPDATA%\镜合\cache\folder_index_{hash}.json`，下次启动可快速加载

### 3.6 src/core/syncer.py（同步执行）

**职责**：执行实际的复制/删除/重命名操作

**核心类**：
```python
class SyncResult:
    success: bool
    bytes_copied: int
    error: Exception | None
    retry_count: int

class Syncer:
    def __init__(self, chunk_size: int, delete_strategy: str):
        self.chunk_size = chunk_size
        self.delete_strategy = delete_strategy  # 'recycle' | 'permanent'
    
    def copy_file(self, src: Path, dst: Path, resume: bool = True) -> SyncResult:
        """复制文件（分块、断点续传、原子替换、属性保留）"""
    
    def delete_file(self, path: Path) -> SyncResult:
        """删除文件（按策略走回收站或永久删除）"""
    
    def rename(self, src: Path, dst: Path) -> SyncResult:
        """重命名/移动"""
    
    def make_dir(self, path: Path) -> SyncResult:
        """创建目录（包括空目录、保留属性）"""
    
    def remove_dir(self, path: Path) -> SyncResult:
        """删除目录（先内部后外部）"""
```

**复制实现关键点**：

```python
def copy_file(self, src: Path, dst: Path, resume: bool = True) -> SyncResult:
    # 1. 启用长路径前缀
    src_long = self._long_path(src)
    dst_long = self._long_path(dst)
    
    # 2. 准备 .tmp 临时文件
    tmp = dst_long.with_suffix(dst_long.suffix + '.镜合tmp')
    
    # 3. 检查断点续传
    start_offset = 0
    if resume and tmp.exists():
        start_offset = tmp.stat().st_size
        # 校验：如果偏移 > 源文件大小，说明残留文件无效，重新开始
        if start_offset >= src.stat().st_size:
            tmp.unlink()
            start_offset = 0
    
    # 4. 分块复制
    with open(src_long, 'rb') as fsrc:
        fsrc.seek(start_offset)
        with open(tmp, 'ab' if start_offset else 'wb') as fdst:
            while True:
                chunk = fsrc.read(self.chunk_size)
                if not chunk:
                    break
                fdst.write(chunk)
                time.sleep(0)  # 让出 CPU
    
    # 5. 复制属性（mtime/atime/隐藏/只读等）
    self._copy_metadata(src_long, tmp)
    
    # 6. 原子替换
    os.replace(tmp, dst_long)
    
    # 7. 校验：mtime 和 size 一致
    if not self._verify(src_long, dst_long):
        raise SyncVerifyError(...)
```

**长路径前缀工具**：
```python
def _long_path(p: Path) -> Path:
    """添加 \\?\ 前缀以支持超过 260 字符的路径"""
    s = str(p.resolve())
    if not s.startswith('\\\\?\\'):
        if s.startswith('\\\\'):  # UNC 路径
            return Path('\\\\?\\UNC\\' + s[2:])
        return Path('\\\\?\\' + s)
    return Path(s)
```

**属性保留**（pywin32）：
```python
def _copy_metadata(src, dst):
    # 1. 复制 mtime/atime（shutil.copystat 会做）
    shutil.copystat(src, dst)
    # 2. 复制 Windows 属性位（隐藏、只读、系统、归档）
    import win32api, win32con
    attrs = win32api.GetFileAttributes(str(src))
    win32api.SetFileAttributes(str(dst), attrs)
```

**符号链接/快捷方式处理**：
- `.lnk` 文件：当作普通文件复制（二进制内容）
- 符号链接（symlink）：用 `os.symlink` 在目标端创建相同链接，不追踪目标
- 检测：`Path.is_symlink()` 或 `os.path.islink()`


### 3.7 src/core/conflict.py（冲突处理）

**职责**：检测冲突、按策略解决冲突

**冲突定义**：
- 双向同步时，两边文件都有变动且内容不同
- 时间戳相同但内容不同（极少见，但首次同步合集模式可能遇到）

**核心类**：
```python
class ConflictInfo:
    file_a: Path
    file_b: Path
    meta_a: FileMetadata
    meta_b: FileMetadata
    reason: str  # 'both_modified' | 'same_mtime_diff_content'

class ConflictResolver:
    def __init__(self, strategy: str, ask_callback: Callable):
        self.strategy = strategy  # 'timestamp' | 'ask'
        self.ask_callback = ask_callback  # 触发 GUI 弹窗
    
    def resolve(self, conflict: ConflictInfo) -> Resolution:
        """返回 Resolution: KEEP_A | KEEP_B | KEEP_BOTH | SKIP"""
        if self.strategy == 'timestamp':
            return KEEP_A if meta_a.mtime > meta_b.mtime else KEEP_B
        else:  # 'ask'
            return self.ask_callback(conflict)  # 阻塞等待用户响应
```

**用户选择模式实现**：
- 工作线程检测到冲突 → put 到 `conflict_queue`
- 主线程 GUI 取出 → 弹窗 → 用户点击 → 结果回 worker
- 期间该文件的同步阻塞，其他文件正常进行

### 3.8 src/core/watcher.py（文件监控）

**职责**：封装 watchdog，输出去抖动后的统一事件

**核心类**：
```python
class FileEvent:
    """统一的文件事件"""
    type: str  # 'created' | 'modified' | 'deleted' | 'moved'
    src_path: Path
    dest_path: Path | None  # 仅 moved 类型有值
    is_directory: bool
    timestamp: float
    source_folder: str  # 'A' or 'B'，标识来自哪一侧

class FolderWatcher:
    def __init__(self, root: Path, source_id: str, callback: Callable):
        self.root = root
        self.source_id = source_id
        self.callback = callback  # 接收 FileEvent
        self._observer = Observer()
    
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def pause(self) -> None:
        """暂停事件分发（同步执行期间用，避免回环）"""
    def resume(self) -> None: ...
```

**关键技术点**：

**1. 事件去抖动（DebounceFilter）**
```python
class DebounceFilter:
    """合并 1 秒窗口内同一文件的多次事件"""
    def __init__(self, window_seconds: float = 1.0):
        self.window = window_seconds
        self._pending: dict[Path, FileEvent] = {}
        self._timer = None
    
    def feed(self, event: FileEvent) -> None:
        """累积事件，到时间统一 flush"""
```

**2. 回环检测（LoopGuard）**
```python
class LoopGuard:
    """记录"自己刚刚同步产生的"文件路径，过滤这些路径产生的回声事件"""
    def __init__(self, ttl_seconds: float = 5.0):
        self.ttl = ttl_seconds
        self._marks: dict[Path, float] = {}  # path -> mark_time
    
    def mark(self, path: Path) -> None:
        """同步前调用，标记目标路径"""
        self._marks[path] = time.time()
    
    def is_loop(self, path: Path) -> bool:
        """判断该路径的事件是否是同步回声"""
        if path in self._marks:
            if time.time() - self._marks[path] < self.ttl:
                return True
            del self._marks[path]
        return False
```

**3. 大量事件目录级降级**
```python
class EventBurstDetector:
    """检测短时间内同一目录下事件爆发，触发目录级扫描"""
    def __init__(self, threshold: int = 100, window: float = 1.0):
        self.threshold = threshold
        self.window = window
        self._counters: dict[Path, list[float]] = {}
    
    def should_fallback(self, dir_path: Path) -> bool:
        """返回 True 表示应丢弃个别事件、改为目录级全量扫描"""
```

### 3.9 src/manager.py（同步管理器）

**职责**：调度多组同步对、串联监控-比对-同步、处理状态持久化

**核心类**：
```python
class SyncPair:
    """一组同步对"""
    id: str            # UUID
    folder_a: Path
    folder_b: Path
    enabled: bool
    initial_strategy: str | None  # 首次同步选择，已完成则为 None

class SyncTask:
    """单个同步任务（队列元素）"""
    pair_id: str
    event: FileEvent
    priority: int  # 数字越小优先级越高

class SyncManager:
    def __init__(self, config: Config):
        self.pairs: dict[str, SyncPair] = {}
        self.watchers: dict[str, tuple[FolderWatcher, FolderWatcher]] = {}
        self.event_queue = queue.PriorityQueue(maxsize=10000)
        self.executor = ThreadPoolExecutor(max_workers=2)
        self.state = SyncState()  # sync_state.json 持久化
        self.loop_guard = LoopGuard()
    
    def start_pair(self, pair_id: str) -> None: ...
    def stop_pair(self, pair_id: str) -> None: ...
    def trigger_manual_sync(self, pair_id: str) -> None:
        """手动触发全量比对同步"""
    
    def recover(self) -> None:
        """启动恢复：清理 .tmp、补齐差异"""
    
    def _scheduler_loop(self) -> None:
        """调度主循环（独立线程）"""
        while not self._stop:
            task = self.event_queue.get(timeout=1)
            self.executor.submit(self._execute_task, task)
    
    def _execute_task(self, task: SyncTask) -> None:
        """执行单个同步任务（worker 线程）"""
        # 1. loop_guard 检查
        # 2. 暂停目标侧 watcher（防回环）
        # 3. 执行同步操作
        # 4. 状态更新
        # 5. 恢复 watcher
        # 6. 状态持久化
```

**任务优先级策略**：
| 操作 | 基础优先级 |
|------|-----------|
| 删除 | 0（最高） |
| 重命名 | 1 |
| 小文件复制（<1MB） | 2 |
| 中文件复制（1MB~100MB） | 3 |
| 大文件复制（>100MB） | 4 |

### 3.10 src/startup.py（开机自启）

**职责**：注册表读写实现开机自启

```python
import winreg

REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "镜合"

def is_enabled() -> bool: ...
def enable(exe_path: Path) -> None:
    # 写入 HKCU\...\Run\镜合 = "C:\path\镜合.exe" --silent
def disable() -> None: ...
```

**注意**：
- 写入时带 `--silent` 参数，开机自启时不弹任何窗口
- exe 路径变化（用户移动了 exe）时自动重新写入



### 3.11 src/gui/tray.py（系统托盘）

**职责**：托盘图标 + 右键菜单 + 双击事件

**核心类**：
```python
class TrayApp:
    def __init__(self, manager: SyncManager, config: Config):
        self.manager = manager
        self.config = config
        self.float_window: FloatWindow | None = None
        self.icon = pystray.Icon(
            "镜合",
            icon=self._load_icon('idle'),
            menu=self._build_menu(),
            title="镜合 — 文件夹同步"
        )
        # 双击检测：pystray 不直接支持，需要拦截左键点击实现
        self._click_times: list[float] = []
    
    def run(self) -> None:
        """阻塞运行，主线程"""
        # 启动状态轮询线程
        threading.Thread(target=self._status_poller, daemon=True).start()
        self.icon.run()
    
    def _build_menu(self) -> pystray.Menu: ...
    
    def _on_left_click(self) -> None:
        """检测双击：500ms 内两次点击"""
        now = time.time()
        self._click_times.append(now)
        self._click_times = [t for t in self._click_times if now - t < 0.5]
        if len(self._click_times) >= 2:
            self._click_times.clear()
            self._toggle_float_window()
    
    def _toggle_float_window(self) -> None:
        """双击托盘 → 弹出/关闭悬浮窗"""
        if self.float_window and self.float_window.is_alive():
            self.float_window.close()
            self.float_window = None
        else:
            self.float_window = FloatWindow(self.manager)
            self.float_window.show()
    
    def _status_poller(self) -> None:
        """轮询 status_queue，更新图标"""
        while True:
            status = status_queue.get()
            self.icon.icon = self._load_icon(status.icon_state)
            if status.notification:
                self.icon.notify(status.notification.message, status.notification.title)
```

**菜单构建**（pystray 使用 `MenuItem` 和 `Menu` 嵌套）：
```python
def _build_menu(self) -> pystray.Menu:
    return pystray.Menu(
        pystray.MenuItem("镜合", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(
            lambda item: f"● 状态：{self._status_text()}",
            None, enabled=False),
        pystray.MenuItem(
            lambda item: "暂停同步" if self.manager.is_running() else "开始同步",
            self._toggle_sync),
        pystray.MenuItem("立即手动同步", self._manual_sync),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("同步模式", pystray.Menu(
            pystray.MenuItem("实时自动",
                lambda: self._set_mode("auto"),
                checked=lambda i: self.config.get("sync.mode") == "auto",
                radio=True),
            pystray.MenuItem("手动触发",
                lambda: self._set_mode("manual"),
                checked=lambda i: self.config.get("sync.mode") == "manual",
                radio=True),
        )),
        # ... 其他菜单项
    )
```

**最终方案**：使用 pywin32 直接调用 `Shell_NotifyIcon` 自实现托盘

**理由**：
- pywin32 已因长路径/属性保留/注册表/设备检测在依赖里，不增加新依赖
- pystray 在不同 Windows 版本上双击行为不一致，是已知问题
- 自实现完全可控，菜单状态切换、双击检测、气泡通知都能精确处理
- 反而能省掉 pystray + 部分 Pillow 占用，打包体积更小

**实现要点**：
```python
import win32gui, win32con, win32api

class TrayIcon:
    WM_TRAY = win32con.WM_USER + 20
    
    def __init__(self):
        # 1. 注册不可见窗口接收消息
        wc = win32gui.WNDCLASS()
        wc.lpfnWndProc = self._wnd_proc
        wc.lpszClassName = "镜合TrayWnd"
        cls = win32gui.RegisterClass(wc)
        self.hwnd = win32gui.CreateWindow(cls, "", 0, 0, 0, 0, 0, 0, 0, 0, None)
        
        # 2. Shell_NotifyIcon 添加图标
        flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
        nid = (self.hwnd, 0, flags, self.WM_TRAY, self._icon_handle, "镜合")
        win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)
    
    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        if msg == self.WM_TRAY:
            if lparam == win32con.WM_LBUTTONDBLCLK:
                self._on_double_click()
            elif lparam == win32con.WM_RBUTTONUP:
                self._show_menu()
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)
```

### 3.12 src/gui/float_window.py（动效悬浮窗）

**职责**：双击触发的无边框窗口，显示同步动画和状态

**核心类**：
```python
class FloatWindow:
    def __init__(self, manager: SyncManager):
        self.manager = manager
        self.root: tk.Tk | None = None
        self.canvas: tk.Canvas | None = None
        self.frames: list[ImageTk.PhotoImage] = []  # 动画帧
        self.frame_index = 0
        self._closed = False
    
    def show(self) -> None:
        """创建窗口、加载动画帧、启动动画循环"""
        self.root = tk.Tk()
        self.root.overrideredirect(True)  # 无边框
        self.root.attributes('-topmost', True)
        self.root.attributes('-alpha', 0.95)  # 轻微透明
        
        # 定位到屏幕右下角（托盘附近）
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w, h = 220, 220
        self.root.geometry(f"{w}x{h}+{sw-w-20}+{sh-h-60}")
        
        self.canvas = tk.Canvas(self.root, width=w, height=h, highlightthickness=0)
        self.canvas.pack()
        
        self._load_frames()
        self._start_animation()
        self._start_status_update()
        
        self.root.mainloop()
    
    def close(self) -> None:
        self._closed = True
        if self.root:
            self.root.quit()
            self.root.destroy()
    
    def is_alive(self) -> bool:
        return not self._closed
    
    def _start_animation(self) -> None:
        """每 100ms 切换一帧"""
        if self._closed: return
        self.canvas.delete("anim")
        self.canvas.create_image(110, 90, image=self.frames[self.frame_index], tags="anim")
        self.frame_index = (self.frame_index + 1) % len(self.frames)
        self.root.after(100, self._start_animation)
    
    def _start_status_update(self) -> None:
        """每 500ms 更新文字状态"""
        if self._closed: return
        stats = self.manager.get_stats()
        self.canvas.delete("text")
        self.canvas.create_text(110, 170,
            text=f"今日同步：{stats.today_count} 个文件\n上次：{stats.last_sync}",
            tags="text", font=("微软雅黑", 9))
        self.root.after(500, self._start_status_update)
```

**动画资源**：
- `assets/anim/idle/` — 空闲状态帧（静态或微动）
- `assets/anim/syncing/` — 同步中帧（文件图标移动）
- `assets/anim/paused/` — 暂停状态
- `assets/anim/error/` — 错误状态

**线程安全**：
- 悬浮窗运行在独立 mainloop（与 pystray 主线程分离）
- 通过 `manager.get_stats()` 只读获取状态，加锁保护
- 关闭时由托盘主线程调用 `close()`，需用 `root.after(0, ...)` 切回 GUI 线程

### 3.13 src/gui/dialogs.py（弹窗）

**职责**：四种弹窗的实现

#### 3.13.1 文件夹对管理弹窗（FolderPairDialog）

```
┌──────────────────────────────────────┐
│ 管理同步文件夹对                  [×] │
├──────────────────────────────────────┤
│ ┌──────────────────────────────────┐ │
│ │ ☑ A: D:\Work    ↔  B: E:\Backup  │ │
│ │ ☑ A: F:\Photos  ↔  B: G:\Mirror  │ │
│ │ ☐ A: ...        ↔  B: ...        │ │
│ └──────────────────────────────────┘ │
│ [新增] [编辑] [删除]                 │
│                       [确定] [取消]  │
└──────────────────────────────────────┘
```

#### 3.13.2 首次同步策略弹窗（InitialSyncDialog）

```
┌────────────────────────────────────────────┐
│ 首次同步策略                            [×] │
├────────────────────────────────────────────┤
│ 检测到这是新配对的文件夹，请选择初始同步方式：│
│                                             │
│ ○ A → B    以 A 为准，B 变为 A 的镜像      │
│            （B 中多余文件会被删除）         │
│                                             │
│ ○ B → A    以 B 为准，A 变为 B 的镜像      │
│            （A 中多余文件会被删除）         │
│                                             │
│ ● A ∪ B    合集模式，互相补齐              │
│            （冲突以时间戳新的为准）         │
│                                             │
│              [开始同步]    [取消]           │
└────────────────────────────────────────────┘
```

#### 3.13.3 冲突选择弹窗（ConflictDialog）

```
┌──────────────────────────────────────┐
│ 文件冲突                          [×] │
├──────────────────────────────────────┤
│ 文件：reports/2025-Q2.xlsx           │
│                                       │
│  A 端：D:\Work\...                   │
│    大小：1.2 MB                       │
│    修改：2025-05-14 10:23:15         │
│                                       │
│  B 端：E:\Backup\...                 │
│    大小：1.3 MB                       │
│    修改：2025-05-14 10:23:15         │
│                                       │
│  [保留 A]  [保留 B]  [都保留(改名)]   │
│  ☐ 对此次同步中的所有冲突应用相同选择 │
└──────────────────────────────────────┘
```

#### 3.13.4 排除规则编辑弹窗（ExcludeRulesDialog）

```
┌──────────────────────────────────────┐
│ 排除规则                          [×] │
├──────────────────────────────────────┤
│ 当前规则（glob 模式）：               │
│ ┌──────────────────────────────────┐ │
│ │ *.tmp                            │ │
│ │ *.swp                            │ │
│ │ ~$*                              │ │
│ │ Thumbs.db                        │ │
│ │ .DS_Store                        │ │
│ │ desktop.ini                      │ │
│ └──────────────────────────────────┘ │
│ [+ 添加] [- 删除] [↺ 恢复默认]      │
│                       [确定] [取消]  │
└──────────────────────────────────────┘
```



---

## 四、关键技术难点与方案

### 4.1 双向同步的回环问题

**问题**：A 文件变动 → 同步到 B → B 端 watchdog 触发 → 又同步回 A → 死循环

**方案**：LoopGuard（事件标记）

```python
# 同步执行流程
def _execute_task(self, task):
    target_path = task.event.dest_path  # 目标侧路径
    
    # 1. 同步前：标记目标路径
    self.loop_guard.mark(target_path, ttl=5.0)
    
    # 2. 暂停目标侧 watcher（双重保险）
    self.watchers[task.pair_id].pause(side='target')
    
    try:
        # 3. 执行同步
        self.syncer.copy_file(src=task.event.src_path, dst=target_path)
    finally:
        # 4. 等待 watchdog 事件传播完毕
        time.sleep(0.5)
        # 5. 恢复 watcher
        self.watchers[task.pair_id].resume(side='target')

# watcher 事件回调
def on_event(event):
    if self.loop_guard.is_loop(event.src_path):
        return  # 丢弃回声事件
    queue.put(event)
```

**为什么需要双重保险**：
- 单纯暂停 watcher：某些场景下 watchdog 仍会捕获到事件（特别是慢速磁盘）
- 单纯 LoopGuard：5 秒 TTL 内可能误伤用户的真实变更
- 两者结合：暂停期间硬过滤 + 暂停后用标记软过滤

### 4.2 Windows 长路径支持

**问题**：Python 的 `open`、`shutil.copy` 等在路径超过 260 字符时报错

**方案**：所有文件操作前自动添加 `\\?\` 前缀

```python
def long_path(p: Path | str) -> str:
    """转换为支持长路径的形式"""
    s = os.path.abspath(str(p))
    if s.startswith('\\\\?\\'):
        return s
    if s.startswith('\\\\'):  # UNC 网络路径
        return '\\\\?\\UNC\\' + s[2:]
    return '\\\\?\\' + s
```

**注意事项**：
- `\\?\` 前缀会绕过 Windows 路径规范化，必须传入完全合法的绝对路径
- `pathlib.Path` 在某些操作中会去掉前缀，关键操作要直接用字符串
- watchdog 监控的路径不能带 `\\?\` 前缀（否则事件路径会带前缀，影响后续比对）

**Python 3.11+** 在 `LongPathsEnabled` 注册表开启时可以原生支持，但不能依赖用户系统配置，仍需手动加前缀保证兼容性。

### 4.3 大量并发文件事件的处理

**场景**：用户解压 2GB 压缩包到同步文件夹，瞬间产生 5000+ 个文件事件

**风险**：
- 队列爆满
- 内存膨胀（每个事件对象约 200 字节，5000 个就是 1MB，不是大问题；但同时复制 5000 个文件会撑爆磁盘 IO）
- 主线程阻塞

**方案**：三层过滤 + 限流

```
[watchdog 原始事件流]
        │
        ▼
┌───────────────────┐
│ DebounceFilter    │ 1秒内同文件多事件合并为一个
└────────┬──────────┘
         │
         ▼
┌───────────────────┐
│ EventBurstDetector│ 1秒内同目录 >100 事件 → 触发目录全量比对
│                   │ 目录全量比对一次产生 1 个 SyncTask（大任务）
└────────┬──────────┘
         │
         ▼
┌───────────────────┐
│ event_queue       │ PriorityQueue maxsize=10000
│                   │ 满了暂停 watcher 5 秒，5 秒后做一次目录比对
└────────┬──────────┘
         │
         ▼
┌───────────────────┐
│ ThreadPoolExecutor│ max_workers=2，控制并发
└───────────────────┘
```

### 4.4 移动硬盘断开恢复

**问题**：用户拔出移动硬盘 → watchdog 报错 → 程序崩溃；插回后无感知

**方案**：

**1. 设备状态监测**
```python
class DeviceMonitor:
    """轮询检查同步对的两端是否可访问"""
    
    def __init__(self, manager, interval: int = 5):
        self.manager = manager
        self.interval = interval
        self._states: dict[str, dict] = {}  # pair_id -> {side_a: bool, side_b: bool}
    
    def _check_loop(self):
        while not self._stop:
            for pair in self.manager.pairs.values():
                a_ok = pair.folder_a.exists() and os.access(pair.folder_a, os.R_OK | os.W_OK)
                b_ok = pair.folder_b.exists() and os.access(pair.folder_b, os.R_OK | os.W_OK)
                
                old = self._states.get(pair.id, {'a': True, 'b': True})
                new = {'a': a_ok, 'b': b_ok}
                
                # 状态变化：从可用变不可用
                if old['a'] and not new['a']:
                    self._on_disconnect(pair, 'a')
                # 状态变化：从不可用变可用
                if not old['a'] and new['a']:
                    self._on_reconnect(pair, 'a')
                # 同理处理 b
                
                self._states[pair.id] = new
            time.sleep(self.interval)
    
    def _on_disconnect(self, pair, side):
        # 1. 暂停该 pair 的同步
        self.manager.pause_pair(pair.id)
        # 2. 托盘气泡通知
        notify(f"设备断开：{getattr(pair, f'folder_{side}')}")
    
    def _on_reconnect(self, pair, side):
        # 1. 重启 watcher（旧的 observer 已失效）
        self.manager.restart_watcher(pair.id)
        # 2. 触发全量比对补齐差异
        self.manager.trigger_manual_sync(pair.id)
        # 3. 通知
        notify(f"设备已重连，正在补齐差异...")
```

**2. 同步操作的防御性编程**
- 每次文件操作前检查路径可访问性
- 操作中遇到 `OSError` 不立刻报错，先检查设备是否还在
- 设备消失则中止当前任务，标记为"待恢复"，加入 `pending_tasks` 列表

### 4.5 断点续传的状态持久化

**核心数据结构**：

```python
# %APPDATA%\镜合\sync_state.json
{
    "version": "1.0",
    "last_save": "2025-05-14 14:30:25",
    "pairs": {
        "uuid-1": {
            "folder_a": "D:\\Work",
            "folder_b": "E:\\Backup",
            "initial_sync_done": true,
            "last_full_scan": "2025-05-14 12:00:00",
            "in_progress": [
                {
                    "src": "D:\\Work\\big.zip",
                    "dst": "E:\\Backup\\big.zip",
                    "tmp": "E:\\Backup\\big.zip.镜合tmp",
                    "size": 1073741824,
                    "offset": 524288000,
                    "started": "2025-05-14 14:25:00"
                }
            ],
            "pending_failed": [
                {
                    "src": "D:\\Work\\locked.docx",
                    "error": "PermissionError: [Errno 13]",
                    "retry_count": 5,
                    "next_retry": "2025-05-14 14:35:00"
                }
            ]
        }
    }
}
```

**保存策略**：
- 每完成一个文件的同步：增量更新（去掉 in_progress 中的项）
- 每 10 秒批量持久化一次（避免高频 IO）
- 程序退出时强制持久化
- atexit 钩子保证异常退出也能保存

**恢复流程**：
```python
def recover(self):
    state = self._load_state()
    for pair_id, pair_state in state['pairs'].items():
        # 1. 处理未完成的复制（in_progress）
        for item in pair_state['in_progress']:
            tmp = Path(item['tmp'])
            src = Path(item['src'])
            if tmp.exists() and src.exists():
                # 校验：tmp 大小 <= src 大小
                if tmp.stat().st_size <= src.stat().st_size:
                    # 加入断点续传队列
                    self._resume_copy(item)
                else:
                    # 残留无效，删除重新复制
                    tmp.unlink()
                    self._restart_copy(item)
        
        # 2. 重试失败队列
        for item in pair_state['pending_failed']:
            self._retry_failed(item)
        
        # 3. 全量比对补齐中断期间的差异
        self.trigger_manual_sync(pair_id)
```

### 4.6 文件属性保留

Windows 文件有这些属性需要保留：

| 属性 | API | 备注 |
|------|-----|------|
| 修改时间（mtime） | `os.utime` | 必须保留，否则比对失效 |
| 访问时间（atime） | `os.utime` | 保留 |
| 创建时间（ctime） | `win32file.SetFileTime` | Windows 特有，需要 pywin32 |
| 只读 | `win32api.SetFileAttributes` | FILE_ATTRIBUTE_READONLY |
| 隐藏 | 同上 | FILE_ATTRIBUTE_HIDDEN |
| 系统 | 同上 | FILE_ATTRIBUTE_SYSTEM |
| 归档 | 同上 | FILE_ATTRIBUTE_ARCHIVE |
| ACL（权限） | 不复制 | 跨设备/跨用户复制 ACL 容易出问题 |

```python
import win32api, win32file, pywintypes

def copy_attributes(src: str, dst: str):
    # 1. mtime/atime
    stat = os.stat(src)
    os.utime(dst, (stat.st_atime, stat.st_mtime))
    
    # 2. Windows 文件属性位
    attrs = win32api.GetFileAttributes(src)
    win32api.SetFileAttributes(dst, attrs)
    
    # 3. 创建时间
    ctime = pywintypes.Time(stat.st_ctime)
    handle = win32file.CreateFile(
        dst, win32file.GENERIC_WRITE, 0, None,
        win32file.OPEN_EXISTING, 0, None)
    win32file.SetFileTime(handle, ctime, None, None)
    handle.close()
```

### 4.7 文件锁定重试机制

```python
class RetryQueue:
    """记录因被占用而暂时无法同步的文件"""
    
    def __init__(self, max_retries: int = 30, interval: int = 10):
        self.max_retries = max_retries
        self.interval = interval
        self._items: dict[Path, RetryItem] = {}
        self._lock = threading.Lock()
    
    def add(self, src: Path, dst: Path) -> None: ...
    
    def _retry_loop(self):
        """每 10 秒尝试一次队列中的所有文件"""
        while not self._stop:
            with self._lock:
                items = list(self._items.values())
            for item in items:
                try:
                    # 尝试以独占模式打开文件，能打开说明已释放
                    with open(item.src, 'rb'):
                        pass
                    self._submit_for_sync(item)
                    self._remove(item.src)
                except (PermissionError, OSError):
                    item.retry_count += 1
                    if item.retry_count >= self.max_retries:
                        logger.warning(f"文件持续被占用，放弃同步：{item.src}")
                        self._remove(item.src)
            time.sleep(self.interval)
```



---

## 五、数据结构总览

### 5.1 配置文件 app.toml

```toml
[sync]
mode = "auto"                  # "auto" | "manual"
conflict_strategy = "timestamp" # "timestamp" | "ask"
debounce_seconds = 1.0
failure_threshold = 0.05
max_concurrent_copies = 2
chunk_size = 4194304            # 4MB
reconnect_probe_interval = 5
event_burst_threshold = 100     # 1秒内同目录事件超此阈值触发目录级扫描
event_queue_max = 10000

[delete]
strategy = "recycle"            # "recycle" | "permanent"

[startup]
enabled = true                  # 开机自启

[logging]
level = "INFO"
max_size_mb = 10
backup_count = 5

[exclude]
patterns = [
    "*.tmp", "*.swp", "~$*",
    "Thumbs.db", ".DS_Store", "desktop.ini",
    "*.镜合tmp",                # 自身的临时文件必须排除
]

[[pairs]]
id = "uuid-1"
folder_a = "D:\\Work"
folder_b = "E:\\Backup"
enabled = true
initial_sync_done = true        # 首次同步是否已完成
```

### 5.2 同步状态 sync_state.json

见 4.5 节示例。

> 注：本项目不使用文件夹索引缓存，启动时直接全量扫描，详见 7.4 节。

---

## 六、关键流程

### 6.1 程序启动流程

```
1. main.py 入口
2. 解析参数（--silent 决定是否开机自启模式）
3. 检查/创建 %APPDATA%\镜合\ 目录
4. 加载 config.toml（不存在则生成默认）
5. 初始化日志
6. 创建 SyncManager
7. 加载 sync_state.json
8. 对每个 pair：
   a. 启动 watcher（开始捕获实时事件，先入队不消费）
   b. 后台扫描 A 和 B 两端，做 diff 比对
   c. 触发离线差异恢复（补齐启动前的所有变更）
   d. 处理 in_progress 残留（断点续传或清理）
   e. 处理 pending_failed 重试
   f. 开始消费实时事件队列
9. 启动 SyncManager 调度线程
10. 启动 DeviceMonitor
11. 启动 RetryQueue 重试线程
12. 创建 TrayApp
13. tray.run()  # 阻塞主线程
```

### 6.2 文件变更同步流程

```
[用户保存了 D:\Work\report.docx]
   │
   ▼
watchdog 触发 FileModifiedEvent
   │
   ▼
LoopGuard.is_loop?  →  是 → 丢弃
   │ 否
   ▼
ExcludeFilter.is_excluded?  →  是 → 丢弃
   │ 否
   ▼
DebounceFilter.feed(event)  →  累积 1 秒
   │
   ▼ (1秒后)
EventBurstDetector 检查  →  目录爆发 → 改为目录级扫描
   │ 正常
   ▼
event_queue.put(SyncTask)
   │
   ▼
调度线程取出 → executor.submit
   │
   ▼
[Worker 线程]
   │
   ├─→ LoopGuard.mark(目标路径)
   ├─→ watcher.pause(目标侧)
   ├─→ 比对源和目标文件
   │     ├─ 相同 → 跳过
   │     ├─ 目标不存在 → 复制
   │     ├─ 目标存在但旧 → 覆盖
   │     ├─ 目标存在但新 → 冲突处理
   │     └─ 目标存在内容不同时间戳同 → 冲突处理
   ├─→ syncer.copy_file (分块、断点续传、属性保留)
   ├─→ 校验 mtime/size 一致
   ├─→ time.sleep(0.5)  # 等 watchdog 事件传播
   ├─→ watcher.resume(目标侧)
   └─→ 状态更新 → status_queue → 托盘图标
```

### 6.3 首次同步流程（A∪B 合集模式）

```
1. 弹窗让用户选择策略
2. 全量扫描 A 和 B
3. 计算 diff：
   - only_in_a:    A 有 B 没有
   - only_in_b:    B 有 A 没有
   - both_diff:    两边都有但不同
   - both_same:    两边都有且相同
4. only_in_a 全部复制到 B
5. only_in_b 全部复制到 A
6. both_diff 按时间戳新旧合并：
   - mtime_a > mtime_b: 复制 A 到 B
   - mtime_b > mtime_a: 复制 B 到 A
   - mtime_a == mtime_b: 弹窗让用户选择
7. both_same 跳过
8. 完成后 initial_sync_done = true，保存配置
9. 启动实时监控
```

### 6.4 退出流程（快速退出 + 断点续传保障）

**设计原则**：用户点退出应立刻响应，不阻塞等待大文件复制完成；依赖断点续传机制保证下次启动能无缝恢复。

```
[用户点击托盘菜单"退出"]
   │
   ▼
TrayApp.on_exit()
   │
   ├─→ 立即更新托盘提示："正在退出..."
   ├─→ 关闭 float_window
   │
   ▼
manager.shutdown(timeout=3)
   │
   ├─→ 设置 stop_flag = True，停止接收新事件
   ├─→ 通知所有 worker 在当前 chunk 写完后停止
   │   （chunk_size=4MB，最长等待约 1 秒）
   ├─→ 等待 worker 退出（最多 3 秒，超时强制终止线程）
   ├─→ 保存所有正在进行的复制进度到 sync_state.json
   │   （记录 .tmp 文件偏移量，下次从此处续传）
   ├─→ 停止 watcher、DeviceMonitor、RetryQueue
   │
   ▼
config.save()  +  logging.shutdown()
   │
   ▼
sys.exit(0)
```

**实现要点**：

```python
class SyncWorker:
    def copy_file_chunked(self, src, dst, ...):
        with open(src, 'rb') as fs, open(tmp, 'ab') as fd:
            while not self.stop_flag.is_set():
                chunk = fs.read(self.chunk_size)
                if not chunk:
                    break
                fd.write(chunk)
                fd.flush()
                # 记录已写偏移
                self.in_progress.update_offset(tmp, fd.tell())
            
            if self.stop_flag.is_set():
                # 不删除 .tmp，保留供下次启动续传
                logger.info(f"中途停止：{src} -> {dst}，已写 {fd.tell()} 字节")
                return SyncResult(success=False, partial=True, offset=fd.tell())
```

**最坏情况**：用户在复制 10GB 文件中途点退出 → 等待当前 4MB 块写完（约 0.1~1 秒）→ 保存偏移量 → 退出。总耗时 < 3 秒。下次启动从断点继续。



---

## 七、性能优化

### 7.1 IO 优先级降低

```python
# Windows API 设置进程 IO 优先级为 LOW
import ctypes
ctypes.windll.kernel32.SetPriorityClass(
    ctypes.windll.kernel32.GetCurrentProcess(),
    0x00100000  # PROCESS_MODE_BACKGROUND_BEGIN
)
```

启用后：
- 进程的所有 IO 自动让步给前台进程
- CPU 优先级也降低
- 用户不会感知卡顿

**注意**：仅在同步执行期间启用，空闲时退出（避免影响日常操作）。

### 7.2 文件夹扫描优化

**慢做法**：`os.listdir` + `os.stat`，每个文件两次系统调用
**快做法**：`os.scandir`，一次调用获取所有元数据

```python
def fast_scan(root: Path) -> Iterator[FileMetadata]:
    """递归扫描，使用 os.scandir 性能最优"""
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    yield FileMetadata(
                        path=Path(entry.path),
                        size=entry.stat(follow_symlinks=False).st_size,
                        mtime=entry.stat(follow_symlinks=False).st_mtime,
                        is_dir=entry.is_dir(follow_symlinks=False),
                        is_symlink=entry.is_symlink(),
                    )
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
        except (PermissionError, OSError) as e:
            logger.warning(f"扫描失败 {current}: {e}")
```

**十万文件实测预期**：
- SSD：约 5~10 秒
- HDD：约 30~60 秒
- USB 3.0 移动硬盘：约 60~120 秒

### 7.3 比对算法优化

**多级比对**：

```
第一级：路径存在性
  └─ 不存在 → 直接同步（最快）

第二级：size 比对
  └─ 不一致 → 直接同步（一次 stat 调用）

第三级：mtime 比对（容差 2 秒，应对 FAT32）
  └─ 时间相差 > 2 秒 → 同步

第四级：blake2b 哈希（仅在前三级不可信时用）
  └─ 哈希不同 → 同步
```

**99% 场景下只走前三级**，性能足够。

### 7.4 不做文件夹索引缓存

**决策**：放弃缓存机制，每次启动直接全量扫描两边文件夹做比对。

**理由**：
- **移动硬盘场景**：硬盘可能在其他电脑被改过，本地缓存反而误导，必须重新扫描才安全
- **缓存维护成本高**：一致性、失效策略、损坏处理逻辑增加 30% 代码复杂度，收益小
- **扫描本身就是对比的一部分**：启动恢复必须做"两边对比"，扫描是必经步骤
- **性能可接受**：
  - SSD 十万文件：< 30 秒
  - HDD 十万文件：< 5 分钟
  - USB 移动硬盘：< 5 分钟
- **频率低**：仅在启动时发生，且后台进行不阻塞用户操作

**启动恢复优化**：
- 扫描期间托盘图标显示"恢复中..."
- 扫描在后台线程进行，托盘和悬浮窗正常响应
- 扫描完成后自动进入实时监控模式

---

## 八、错误处理与日志

### 8.1 错误分类

| 错误类型 | 处理 | 日志级别 |
|---------|------|---------|
| 文件被占用 | 加入 RetryQueue | WARNING |
| 路径权限不足 | 跳过、记录、不重试 | WARNING |
| 磁盘空间不足 | 暂停该 pair、通知用户 | ERROR |
| 设备消失 | 暂停该 pair、等待重连 | ERROR |
| 路径过长（>32767）| 跳过、记录 | ERROR |
| 哈希校验失败 | 重试 3 次，仍失败则跳过 | ERROR |
| 配置文件损坏 | 备份后重置为默认 | ERROR |
| 致命错误（OOM 等）| 写 crash.log，托盘通知 | CRITICAL |

### 8.2 日志格式

**运行日志（app.log）**：
```
2025-05-14 14:23:15 | core.syncer | INFO | 开始复制：D:\Work\big.zip -> E:\Backup\big.zip (1.2GB)
2025-05-14 14:23:18 | core.syncer | DEBUG | 已复制 524288000/1073741824 字节
2025-05-14 14:23:25 | core.syncer | INFO | 复制完成：耗时 10s，速度 100MB/s
2025-05-14 14:23:25 | core.syncer | WARNING | 文件被占用：D:\Work\report.docx，加入重试队列
```

**业务日志（sync.log）**：
```
2025-05-14 14:23:15 | sync | INFO | [pair-1] 同步开始
2025-05-14 14:23:30 | sync | INFO | [pair-1] 本批次：新增 12，更新 5，删除 2，跳过 1，失败 0
2025-05-14 14:24:00 | sync | INFO | [pair-1] 同步完成：耗时 45s
```

**崩溃日志（crash.log）**：
```
独立文件，仅记录致命错误的完整 traceback
保留最近 10 次崩溃记录
```

---

## 九、测试策略

### 9.1 单元测试

| 模块 | 测试重点 |
|------|---------|
| filter.py | glob 匹配各种模式（含目录、含通配符、否定模式） |
| comparator.py | 元数据比对、diff 算法正确性 |
| syncer.py | 复制/删除/重命名、断点续传、属性保留、长路径 |
| conflict.py | 时间戳策略、用户选择策略、回调机制 |
| watcher.py | 去抖动、回环检测、爆发检测 |
| config.py | 默认配置、读写、变更通知 |

### 9.2 集成测试

| 场景 | 验证点 |
|------|--------|
| 双向同步基本流 | A 改 → B 同步；B 改 → A 同步 |
| 回环检测 | A 同步到 B 不会触发 B 反向同步 |
| 冲突处理 | 时间戳策略和用户选择策略均能正确解决 |
| 断点续传 | 复制中途 kill 进程，重启后从断点继续 |
| 设备拔出 | 移动硬盘拔出再插回，自动恢复同步 |
| 大文件 | 5GB 单文件分块复制 |
| 多文件 | 10000 个小文件批量同步 |
| 长路径 | 路径深度 > 260 字符的文件 |
| 特殊文件名 | 含中文/空格/特殊字符 |
| 隐藏/只读文件 | 属性正确保留 |

### 9.3 性能测试

| 指标 | 目标 |
|------|------|
| 十万文件首次扫描（SSD） | < 30 秒 |
| 十万文件首次扫描（USB HDD） | < 5 分钟 |
| 单文件实时同步延迟 | < 2 秒（去抖+处理） |
| CPU 占用（同步中） | < 30% |
| 内存占用（稳态） | < 200MB |
| 内存占用（峰值，万级队列） | < 500MB |

---

## 十、打包与分发

### 10.1 PyInstaller 配置

`镜合.spec`：
```python
# -*- mode: python ; coding: utf-8 -*-
a = Analysis(
    ['src/main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('assets', 'assets'),
    ],
    hiddenimports=['pystray._win32', 'PIL._tkinter_finder'],
    hookspath=[],
    runtime_hooks=[],
    excludes=['matplotlib', 'numpy', 'scipy', 'pandas'],  # 减小体积
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(
    pyz, a.scripts, a.binaries, a.zipfiles, a.datas,
    name='镜合',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,             # UPX 压缩
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,        # 无控制台窗口
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon.ico',
    onefile=True,         # 单文件
)
```

### 10.2 打包命令

```cmd
pyinstaller 镜合.spec --noconfirm --clean
```

### 10.3 体积估算

| 项 | 大小 |
|----|------|
| Python 解释器 | ~10MB |
| tkinter | ~2MB |
| watchdog + pywin32 | ~5MB |
| Pillow（仅动画用） | ~2MB |
| 应用代码 | <500KB |
| 资源（图标、动画） | <500KB |
| UPX 压缩后总计 | **15~18MB** |

### 10.4 分发清单

- `镜合.exe` — 主程序（单文件）
- `README.txt` — 使用说明（可选）

用户拿到 exe 双击即可运行，无需任何安装步骤。

---

## 十一、安全与合规

### 11.1 不读取敏感数据

- 程序只做文件复制，不读取文件内容（除复制时的字节流）
- 不上传任何数据到网络
- 不收集用户行为数据

### 11.2 写入位置安全

- exe 所在目录：完全只读，不写任何文件
- 数据目录：限定在 `%APPDATA%\镜合\`，不污染系统其他位置
- 同步目标：仅用户配置的两个文件夹，不越界

### 11.3 删除保护

- 默认走系统回收站（send2trash）
- 永久删除模式需用户主动开启
- 删除前记录日志（哪个文件、为什么删除）

### 11.4 配置文件保护

- TOML 配置不存储任何凭据
- sync_state.json 仅包含路径和进度，无敏感数据

---

## 十二、未来可扩展点（v1.0 不做）

| 扩展点 | 说明 |
|--------|------|
| 网络同步 | 通过 SMB/FTP/SSH 同步到远程服务器 |
| 加密同步 | 同步前加密、解密 |
| 增量备份 | 保留多版本历史 |
| 同步规则 | 仅同步特定时间段、仅同步特定大小 |
| 多设备协同 | 三个或更多文件夹的同步链 |
| 命令行模式 | CLI 接口，方便脚本调用 |
| 国际化 | 多语言支持 |

---

## 十三、参考实现

| 类似项目 | 借鉴点 |
|---------|--------|
| FreeFileSync | 双向同步策略、冲突处理 UI |
| SyncToy（已停产）| Windows 风格的极简界面 |
| Syncthing | 增量索引和事件处理 |
| robocopy | Windows 原生属性保留逻辑 |


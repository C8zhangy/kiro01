# 阶段一：基础设施

> 5 个步骤，目标：搭起项目骨架，让程序能启动、能加载配置、能记日志、能优雅退出。

---

## 步骤 1.1 — 项目骨架与目录创建

### ① 目标
建立标准的 Python 项目目录结构，让后续模块有明确的归属位置。

### ② 前置依赖
无（首个步骤）。

### ③ 产出物

```
src/
├── __init__.py
├── core/__init__.py
├── gui/__init__.py
└── utils/__init__.py
tests/
├── __init__.py
├── unit/__init__.py
└── integration/__init__.py
assets/
├── icons/        # 占位
└── anim/         # 占位
.gitignore
pyproject.toml    # 仅声明项目元数据，不引入构建工具
```

### ④ 实现要点
- 所有 `__init__.py` 留空（不在 `__init__` 里写 import，避免循环依赖）
- `.gitignore` 包含：`__pycache__/`、`*.pyc`、`logs/`、`dist/`、`build/`、`*.spec` 备份、`.venv/`、`%APPDATA%` 数据
- `pyproject.toml` 写明 `name = "镜合"`、`requires-python = ">=3.11"`，依赖列表

### ⑤ 验收标准
- [ ] `src/` 下三个子包目录都存在且有 `__init__.py`
- [ ] `tests/` 下两个子目录都存在
- [ ] `.gitignore` 能屏蔽 `__pycache__` 和 `logs/`
- [ ] `python -c "import src"` 不报错（虽然没内容，但导入要通过）

### ⑥ 验证方法
```cmd
python -c "import sys; sys.path.insert(0, 'src'); import core, gui, utils; print('ok')"
```
输出 `ok` 即通过。

### ⑦ 风险与注意
- 不要在 `src/__init__.py` 里写 `from .xxx import *`，会埋下循环依赖
- pyproject.toml 不需要立刻配 setuptools，本项目最终是 PyInstaller 打包

---

## 步骤 1.2 — 路径工具与数据目录初始化

### ① 目标
提供两个核心能力：(1) 长路径前缀转换 (2) 自动创建并返回 `%APPDATA%\镜合\` 数据目录。

### ② 前置依赖
1.1。

### ③ 产出物

`src/utils/paths.py`，公共接口：

```python
def to_long_path(p: str | Path) -> str:
    """将路径转换为支持 >260 字符的 \\?\ 前缀形式"""

def get_app_data_dir() -> Path:
    """返回 %APPDATA%\镜合\，不存在则创建"""

def get_config_path() -> Path:
    """返回 %APPDATA%\镜合\config\app.toml"""

def get_log_dir() -> Path:
    """返回 %APPDATA%\镜合\logs\，不存在则创建"""

def get_state_path() -> Path:
    """返回 %APPDATA%\镜合\sync_state.json"""

def normalize_path(p: str | Path) -> Path:
    """统一路径形式：去前缀、转绝对、保持原始大小写"""
```

### ④ 实现要点
- `to_long_path` 处理 UNC 路径（`\\server\share` → `\\?\UNC\server\share`）
- `get_app_data_dir` 用 `os.environ['APPDATA']`，找不到时回退 `pathlib.Path.home() / 'AppData' / 'Roaming'`
- 目录创建用 `Path.mkdir(parents=True, exist_ok=True)`
- 路径中的 `镜合` 用字符串而非常量（中文目录名要确认 Windows 能正确处理）

### ⑤ 验收标准
- [ ] 调用 `get_app_data_dir()` 后，`%APPDATA%\镜合\` 实际存在
- [ ] 调用 `get_log_dir()` 后，`%APPDATA%\镜合\logs\` 实际存在
- [ ] `to_long_path('C:\\foo')` 返回 `\\?\C:\foo`
- [ ] `to_long_path('\\\\server\\share\\file')` 返回 `\\?\UNC\server\share\file`
- [ ] `to_long_path` 对已带 `\\?\` 前缀的路径不重复添加

### ⑥ 验证方法
单元测试 `tests/unit/test_paths.py`：

```python
def test_long_path_basic():
    assert to_long_path("C:\\foo\\bar") == "\\\\?\\C:\\foo\\bar"

def test_long_path_unc():
    assert to_long_path("\\\\server\\share") == "\\\\?\\UNC\\server\\share"

def test_long_path_idempotent():
    assert to_long_path("\\\\?\\C:\\foo") == "\\\\?\\C:\\foo"

def test_app_data_dir_created():
    d = get_app_data_dir()
    assert d.exists() and d.is_dir()
```

运行 `pytest tests/unit/test_paths.py -v` 全绿。

### ⑦ 风险与注意
- 中文目录名在某些非 UTF-8 环境（旧版本 cmd）显示乱码，但文件操作不受影响
- `\\?\` 前缀的路径必须是绝对路径，必须先 `os.path.abspath`
- `pathlib.Path` 对 `\\?\` 前缀的处理在不同 Python 版本有差异，关键操作直接用字符串

---

## 步骤 1.2.5 — 时间戳工具

### ① 目标
提供统一的时间字符串生成函数，确保整个项目所有时间戳格式一致（精确到秒）。

### ② 前置依赖
1.1（项目骨架）。

### ③ 产出物

`src/utils/timestamp.py`：

```python
def now_str() -> str:
    """返回当前时间的标准字符串：YYYY-MM-DD HH:MM:SS"""

def from_epoch(t: float) -> str:
    """将 Unix 时间戳转换为标准字符串"""

def filename_stamp() -> str:
    """返回适合用作文件名的时间戳：YYYYMMDD_HHMMSS（无空格无冒号）"""

def parse_str(s: str) -> datetime:
    """解析标准格式字符串为 datetime 对象"""

# 常量
TS_FORMAT = "%Y-%m-%d %H:%M:%S"
TS_FORMAT_FILENAME = "%Y%m%d_%H%M%S"
```

### ④ 实现要点

- 唯一格式常量 `TS_FORMAT = "%Y-%m-%d %H:%M:%S"`，所有调用必须用它
- `now_str()` 是项目内**唯一**生成"当前时间字符串"的入口，禁止任何其他模块自己 `strftime`
- `from_epoch` 用于把 `os.stat().st_mtime` 转字符串
- `filename_stamp()` 用于备份文件名（不能含 `:` 因为 Windows 不允许）
- `parse_str` 兼容旧数据时用，正常流程不需要

### ⑤ 验收标准
- [ ] `now_str()` 返回格式严格匹配正则 `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$`
- [ ] 多次调用结果不同（每次都是当下时间）
- [ ] `from_epoch(0)` 返回 `1970-01-01 08:00:00`（北京时间）或 `1970-01-01 00:00:00`（UTC，需明确选哪个）
- [ ] `filename_stamp()` 返回格式 `^\d{8}_\d{6}$`
- [ ] `parse_str(now_str())` 不抛异常，返回的 datetime 与原时间相差 < 1 秒

### ⑥ 验证方法

```python
def test_now_str_format():
    s = now_str()
    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", s)

def test_from_epoch():
    s = from_epoch(1715661600)  # 2024-05-14 14:00:00 UTC
    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", s)

def test_filename_stamp():
    s = filename_stamp()
    assert re.match(r"^\d{8}_\d{6}$", s)

def test_roundtrip():
    s = now_str()
    dt = parse_str(s)
    assert dt.strftime(TS_FORMAT) == s
```

### ⑦ 风险与注意
- **时区**：本地时间 vs UTC。本项目用本地时间（用户日常习惯），统一不带时区标识。文档说明此约定。
- 不要用 `time.strftime`，必须用 `datetime` 模块（更标准）
- `parse_str` 输入格式不符时抛 `ValueError`，不要静默返回 None
- 后续所有模块（config、logger、syncer、state、manager）都要 `from utils.timestamp import now_str` 调用

---

## 步骤 1.3 — 配置管理模块

### ① 目标
提供 TOML 配置的加载、保存、点号路径访问、变更监听能力。配置文件不存在时自动生成默认配置。

### ② 前置依赖
1.2（用到 `get_config_path`）。

### ③ 产出物

`src/config.py`，公共接口：

```python
class Config:
    def __init__(self, path: Path | None = None): ...
    def load(self) -> None: ...
    def save(self) -> None: ...
    def get(self, key: str, default=None):
        """支持 'sync.mode' 这样的点号路径"""
    def set(self, key: str, value) -> None:
        """设置后自动保存并通知监听者"""
    def on_change(self, key: str, callback: Callable) -> None: ...

def get_default_config() -> dict:
    """返回内嵌的默认配置字典"""
```

### ④ 实现要点
- 读用 Python 3.11 内置 `tomllib`（二进制模式打开）
- 写用 `tomli_w`
- 保存用原子写入：写 `.tmp` 后 `os.replace`
- 默认配置硬编码在 `get_default_config()`，与 `config/app.toml` 模板保持同步
- 监听器按 `key` 注册，set 时只通知关心该 key 的监听者
- `Config` 不做单例，由 `main.py` 持有唯一实例

### ⑤ 验收标准
- [ ] 配置文件不存在时，`load()` 创建默认配置文件并加载
- [ ] `config.get('sync.mode')` 返回 `"auto"`（默认值）
- [ ] `config.set('sync.mode', 'manual')` 后磁盘文件已更新
- [ ] 注册的监听器在 `set` 时被回调
- [ ] 保存中途断电（模拟：写到一半 raise），`.tmp` 残留不影响下次读取
- [ ] 配置文件损坏（手动改成无效 TOML）时，备份原文件、重置为默认、记录 ERROR 日志

### ⑥ 验证方法

单元测试 `tests/unit/test_config.py`：

```python
def test_default_creation(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    assert (tmp_path / "app.toml").exists()
    assert cfg.get("sync.mode") == "auto"

def test_dot_path_get_set(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    cfg.set("sync.mode", "manual")
    cfg.load()  # 重新加载验证持久化
    assert cfg.get("sync.mode") == "manual"

def test_listener_called(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    called = []
    cfg.on_change("sync.mode", lambda v: called.append(v))
    cfg.set("sync.mode", "manual")
    assert called == ["manual"]

def test_atomic_write(tmp_path):
    # 写入异常时不破坏原文件
    ...

def test_corrupt_recovery(tmp_path):
    # 损坏配置自动恢复
    ...
```

### ⑦ 风险与注意
- `tomli_w` 写出的 TOML 注释会丢失。本项目对此可接受（注释只在模板里）
- 监听器回调里再次 `set` 同一 key 会死循环，需要做"正在通知中"标记
- TOML 不支持 `None`，配置项默认值用空字符串或省略字段

---

## 步骤 1.4 — 双日志系统

### ① 目标
建立"运行日志 + 业务日志"两个独立日志通道，支持轮转，格式统一。

### ② 前置依赖
1.2（用到 `get_log_dir`）。

### ③ 产出物

`src/logger.py`，公共接口：

```python
def setup_logging(level: str = "INFO", log_dir: Path | None = None) -> None:
    """初始化全局日志配置"""

def get_app_logger(module_name: str) -> logging.Logger:
    """获取运行日志的 logger（按模块名）"""

def get_sync_logger() -> logging.Logger:
    """获取业务日志的 logger（统一名 'sync'）"""
```

### ④ 实现要点
- 运行日志：`app.log`，`RotatingFileHandler`，10MB × 5 份
- 业务日志：`sync.log`，独立 logger 名 `"sync"`，`propagate=False` 避免回流到根
- 格式：`%(asctime)s | %(name)s | %(levelname)s | %(message)s`
- 时间格式：`%Y-%m-%d %H:%M:%S`
- 编码：utf-8（中文路径要支持）
- `setup_logging` 是幂等的，重复调用不会重复添加 handler
- DEBUG 级别下额外打开控制台输出，方便开发调试

### ⑤ 验收标准
- [ ] 调用 `setup_logging("INFO")` 后，`%APPDATA%\镜合\logs\app.log` 被创建
- [ ] `get_app_logger("test").info("hello")` 写入 `app.log`，格式正确
- [ ] `get_sync_logger().info("synced")` 写入 `sync.log`，**不**写入 `app.log`
- [ ] 写入 11MB 内容后，`app.log.1` 自动产生（轮转生效）
- [ ] 中文消息（如"复制完成：D:\工作"）写入无乱码
- [ ] DEBUG 级别下控制台有彩色或纯文本输出

### ⑥ 验证方法

```python
def test_app_log_written(tmp_path):
    setup_logging("INFO", tmp_path)
    get_app_logger("test").info("hello")
    content = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "hello" in content
    assert "test" in content
    assert "INFO" in content

def test_sync_log_isolation(tmp_path):
    setup_logging("INFO", tmp_path)
    get_sync_logger().info("synced")
    assert "synced" in (tmp_path / "sync.log").read_text(encoding="utf-8")
    assert "synced" not in (tmp_path / "app.log").read_text(encoding="utf-8")

def test_chinese_support(tmp_path):
    setup_logging("INFO", tmp_path)
    get_app_logger("test").info("复制：D:\\工作")
    assert "工作" in (tmp_path / "app.log").read_text(encoding="utf-8")

def test_setup_idempotent(tmp_path):
    setup_logging("INFO", tmp_path)
    setup_logging("INFO", tmp_path)
    handlers = logging.getLogger().handlers
    assert len(handlers) <= 2  # 不重复添加
```

### ⑦ 风险与注意
- Windows 下 `logging.FileHandler` 默认编码是系统编码（可能是 GBK），必须显式 `encoding="utf-8"`
- `RotatingFileHandler` 在多线程/多进程下可能竞争写入，本项目单进程多线程，加 `delay=True` 避免启动时立刻打开文件
- `sync` logger 的 `propagate=False` 容易忘，忘了会导致业务日志同时进 app.log
- 不要在模块导入时调用 `setup_logging`，必须由 `main.py` 显式触发

---

## 步骤 1.5 — 入口骨架（最小可启动）

### ① 目标
让程序能"启动 → 加载配置 → 初始化日志 → 注册退出钩子 → 打印启动消息 → 优雅退出"。这是后续所有模块的容器。

### ② 前置依赖
1.2、1.3、1.4。

### ③ 产出物

`src/main.py`：

```python
def main(argv: list[str] | None = None) -> int:
    """程序入口，返回退出码"""

def parse_args(argv: list[str]) -> Namespace: ...
def init_app(args: Namespace) -> tuple[Config, Logger]: ...
def shutdown(config: Config) -> None: ...

if __name__ == "__main__":
    sys.exit(main())
```

### ④ 实现要点
- 命令行参数：`--silent`（开机自启用，不弹任何窗口；当前阶段先打印日志即可）
- 启动顺序固定：路径工具 → 日志 → 配置 → （此阶段先到这里）
- 顶层 `try/except`：捕获所有未处理异常，写入 `crash.log`，再 raise
- `atexit.register(shutdown)`：保证退出时 config 持久化
- 信号处理：`signal.signal(SIGINT, ...)` 让 Ctrl+C 走优雅退出
- 启动日志：`INFO | main | 镜合 启动 v1.0`

### ⑤ 验收标准
- [ ] `python -m src.main` 能启动，3 秒内打印启动日志后退出（当前没有事件循环）
- [ ] `python -m src.main --silent` 静默启动（不输出到控制台，但日志文件有记录）
- [ ] 启动后 `%APPDATA%\镜合\config\app.toml` 和 `logs\app.log` 都被创建
- [ ] 启动期间故意 raise 异常（如改 main 里加一行 `raise RuntimeError`），`logs\crash.log` 包含完整 traceback
- [ ] Ctrl+C 触发优雅退出（日志有"退出"记录）

### ⑥ 验证方法

```cmd
:: 1. 正常启动
python -m src.main

:: 2. 检查文件创建
dir %APPDATA%\镜合\config
dir %APPDATA%\镜合\logs

:: 3. 静默启动
python -m src.main --silent

:: 4. 异常路径（手动改代码 raise 一次）
python -m src.main
type %APPDATA%\镜合\logs\crash.log
```

### ⑦ 风险与注意
- 不要在 `main.py` 里写业务逻辑，只做装配和生命周期管理
- `--silent` 下不能调用 `print`，所有输出走 logger
- Windows 下 `signal.SIGINT` 的处理在 PyInstaller 打包后行为不同，控制台版本可处理，无窗口版本接收不到
- 顶层异常处理不能 swallow exception 后正常退出，必须 `raise` 或 `sys.exit(1)`，否则后续无法在 PyInstaller 启动器层面捕获

---

## 阶段一完成标志

- [ ] 5 个步骤全部通过验收
- [ ] `python -m src.main` 能启动并正常退出
- [ ] `%APPDATA%\镜合\` 目录结构完整
- [ ] 单元测试 `pytest tests/unit/ -v` 全绿
- [ ] code-map.md 更新：模块职责表已填入 paths/config/logger/main 四个模块

# 任务卡：3.4 动效悬浮窗

> 规划者：planner-window
> 创建时间：2026-05-19 10:39:17
> 任务卡版本：3.4-v1
> 对应开发步骤：docs/dev-steps/03-stage3-gui.md 步骤 3.4
> 执行者：GPT-5.5（详尽风格）

## 1. 任务范围

做：实现 `src/gui/float_window.py` 的 `FloatWindow` 类（tkinter + Pillow 帧动画）；为 TrayApp 增补 `get_current_state()` 公共方法；准备 4 个状态的占位 PNG 帧；编写单元测试 `tests/unit/test_float_window.py`（用 mock tkinter） + 手动测试 `tests/manual/float_window_smoke.py`。
不做：不集成到 main；不实现真实精美动画（用占位图）；不修改 manager；FloatWindow **不直接持有 manager**，通过 callback 解耦。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 3.3 | `TrayApp` 已含 `_compute_state()` 私有方法 → 本步骤需补充 `get_current_state() -> str` 公共方法（仅一行：`return self._compute_state()`） |
| 2.9 | `SyncManager.get_stats() -> SyncStats`（字段：success / failed / skipped / today_count / last_sync） |
| 1.4 | `get_app_logger(name)` |

**新增第三方依赖**：
- `Pillow`：tkinter 加载 PNG 必须用 `PIL.Image` + `PIL.ImageTk`（tkinter 原生 PhotoImage 不支持 PNG 透明）
- 安装：`.venv/Scripts/pip install Pillow`

**重要约束（GPT-5.5 必读）**：
- FloatWindow 不接收 manager 实例，接收 `state_provider: Callable[[], str]` 和 `stats_provider: Callable[[], SyncStats]` 两个回调
- `state_provider` 由 TrayApp 提供（即 `tray_app.get_current_state`）
- `stats_provider` 由 TrayApp 包装 `manager.get_stats`
- 这是为了解耦 + 便于测试

## 3. 接口契约

```python
from __future__ import annotations
import tkinter as tk
import threading
from pathlib import Path
from typing import Callable, Optional
from dataclasses import dataclass

from PIL import Image, ImageTk

from src.logger import get_app_logger


# 状态字符串常量（与 tray_app 保持一致）
STATE_IDLE: str = "idle"
STATE_SYNCING: str = "syncing"
STATE_PAUSED: str = "paused"
STATE_ERROR: str = "error"

# 窗口尺寸（dev-steps 规定）
WINDOW_W: int = 220
WINDOW_H: int = 220

# 屏幕边距（贴近右下角托盘）
MARGIN_RIGHT: int = 20
MARGIN_BOTTOM: int = 60

# 动画帧率（10fps，dev-steps 规定）
ANIM_INTERVAL_MS: int = 100

# 文字刷新间隔
STATS_INTERVAL_MS: int = 500

# 透明度
ALPHA: float = 0.95

# 字体
TEXT_FONT: tuple = ("微软雅黑", 9)


@dataclass(frozen=True)
class StatsSnapshot:
    """从 SyncStats 抽出的只读快照（避免 FloatWindow 直接依赖 SyncStats 类型）。

    Attributes:
        today_count: 今日同步条数
        last_sync: 上次同步时间字符串（YYYY-MM-DD HH:MM:SS 或空）
    """
    today_count: int
    last_sync: str


class FloatWindow:
    """无边框悬浮窗，显示状态动画 + 同步统计。

    设计：
    - 整个生命周期运行在自己的 GUI 线程（`run_threaded()` 启动）
    - 不直接依赖 manager；通过 state_provider/stats_provider 回调读数据
    - close() 线程安全（外部线程通过 root.after(0, _do_close) 切回 GUI 线程）
    """

    def __init__(
        self,
        anim_dir: Path,
        state_provider: Callable[[], str],
        stats_provider: Callable[[], StatsSnapshot],
    ) -> None:
        """
        Args:
            anim_dir: 包含 4 个状态子目录的根（idle/、syncing/、paused/、error/）
                每个子目录含若干 frame_*.png；至少 idle/ 必须存在且至少 1 帧
            state_provider: 返回当前状态字符串（4 常量之一）的回调
            stats_provider: 返回 StatsSnapshot 的回调
        Raises:
            FileNotFoundError: anim_dir 或 idle/ 子目录或 idle 帧缺失
        """

    def run_threaded(self) -> None:
        """在独立 daemon 线程中创建窗口并启动 mainloop。

        非阻塞：调用立即返回；窗口生命周期独立。
        重复调用：第一次后 is_alive()=True 时空操作。
        """

    def close(self) -> None:
        """请求关闭窗口（线程安全）。

        通过 `root.after(0, _do_close)` 切到 GUI 线程执行实际销毁。
        重复调用不出错。
        """

    def is_alive(self) -> bool:
        """窗口是否仍在显示（用于 TrayApp 判断双击是显示还是隐藏）。

        Returns: True 仅当窗口已创建且未关闭
        """
```

**TrayApp 增补接口**（修改 `src/gui/tray_app.py`）：

```python
class TrayApp:
    # 已有方法保持不变；新增：

    def get_current_state(self) -> str:
        """供外部（如 FloatWindow）查询当前状态。

        实质就是公开 _compute_state，不缓存（每次重算）。

        Returns: 4 个状态常量之一
        """
        return self._compute_state()
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 独立 GUI 线程 + daemon=True | run_threaded 内 `threading.Thread(target=_run, daemon=True)` | dev-steps 第 ⑦ 节明确：mainloop 阻塞 | 主线程不能调 mainloop（会阻塞 TrayIcon） |
| state/stats 用 callback 注入 | 不直接持有 manager 引用 | 解耦 + 测试友好 | TrayApp 创建时传 `lambda: tray_app.get_current_state()` 等 |
| PNG 加载用 Pillow | tkinter 原生 PhotoImage 不支持 PNG alpha | 透明动画质量 | 必须先 `pip install Pillow` |
| 帧图片必须保留引用 | self.frames[state] = [PhotoImage1, ...] | tkinter 不持有引用就 GC | 不要在 _anim_loop 里临时变量加载，必须 init 时一次性加载到 self.frames |
| 关闭用 after(0, ...) 切线程 | close 可能从任意线程调，但 destroy 必须在 GUI 线程 | tkinter 跨线程操作不安全 | 不能直接 `self.root.destroy()` |
| overrideredirect 后没有标准关闭按钮 | 双击托盘外部触发 close；窗口本身不可关 | 设计预期 | 不要绑定 ESC（Esc 在 overrideredirect 不可用） |
| alpha 0.95 显卡兼容性 | 出错时降级 1.0 | dev-steps 第 ⑦ 节 | try/except 包住 attributes('-alpha', ...) |
| 动画状态切换 | _anim_loop 每次重新读 state，state 变化时帧索引归零 | 否则切换状态后帧索引越界 | self.frame_idx 必须 % len(frames[current_state])，不要用旧 state 的长度 |
| 帧间隔 100ms（10fps） | dev-steps 规定 | CPU 友好 | 不要写 50ms（过快，闪烁） |
| 单帧状态 | paused/error 可能只有 1 帧 → frame_idx 永远 0 | 兼容静态 | 单帧别报错；len(frames)=1 时 (idx+1)%1 = 0 |
| stats_provider 异常处理 | 提供失败时显示 "—"，不让 _stats_loop 崩 | 健壮 | 必须 try/except 包住 stats_provider() 调用 |

## 4.1 易错点详解

### 易错点 W2-1：mainloop 必须在自己线程，不能跨线程操作 UI

```python
def run_threaded(self) -> None:
    """启动 GUI 线程。"""
    if self._gui_thread is not None and self._gui_thread.is_alive():
        return  # 幂等
    self._closed = False
    self._gui_thread = threading.Thread(
        target=self._run, name="FloatWindowGUI", daemon=True,
    )
    self._gui_thread.start()

def _run(self) -> None:
    """GUI 线程入口（创建窗口 + mainloop）。"""
    log = get_app_logger(__name__)
    try:
        self._build_window()
        self._load_frames()
        self._anim_loop()
        self._stats_loop()
        self.root.mainloop()  # 阻塞直到 destroy
    except Exception:
        log.exception("FloatWindow GUI 线程异常")
    finally:
        self._closed = True
        self.root = None
```

**关键点**：
- `_run` 必须在 daemon 线程执行；主线程绝对不能调
- `self.root` 在 GUI 线程内创建，外部线程不能访问其方法（除了通过 `after`）
- mainloop 退出后必须把 `self.root = None`，让 is_alive 返回 False

### 易错点 W2-2：close 必须 after(0, ...) 切线程

```python
def close(self) -> None:
    """外部线程调用安全。"""
    if self._closed or self.root is None:
        return
    try:
        # after(0, ...) 把任务排入 GUI 线程的事件队列
        self.root.after(0, self._do_close)
    except (tk.TclError, RuntimeError):
        # root 已 destroy 或 mainloop 未启动时触发
        pass

def _do_close(self) -> None:
    """实际销毁窗口（必在 GUI 线程内执行）。"""
    if self._closed or self.root is None:
        return
    try:
        self.root.destroy()
    except tk.TclError:
        pass
    self._closed = True
```

**关键点**：
- close 可能在 mainloop 启动前调（提前关闭）→ try/except TclError 兜底
- 不要直接 `self.root.destroy()` 在外部线程，会 segfault 或 RuntimeError
- `_closed` 标记保证幂等

### 易错点 W2-3：PhotoImage 必须保留引用，否则 GC 后图片消失

```python
def _load_frames(self) -> None:
    """加载所有状态的所有帧到内存。

    self.frames: dict[state, list[ImageTk.PhotoImage]]
    必须保留引用！tkinter 不持有 PhotoImage 引用，GC 后画面变白。
    """
    log = get_app_logger(__name__)
    self.frames: dict[str, list] = {}

    for state in (STATE_IDLE, STATE_SYNCING, STATE_PAUSED, STATE_ERROR):
        state_dir = self.anim_dir / state
        frames = []
        if state_dir.is_dir():
            png_files = sorted(state_dir.glob("frame_*.png"))
            for fp in png_files:
                try:
                    img = Image.open(fp).convert("RGBA")
                    frames.append(ImageTk.PhotoImage(img))
                except Exception:
                    log.exception("加载帧 %s 失败", fp)

        # fallback：缺失则用 idle 的第一帧（idle 启动时已校验存在）
        if not frames:
            if state == STATE_IDLE:
                raise FileNotFoundError(
                    f"idle/ 必须含至少一帧 frame_*.png：{state_dir}",
                )
            log.warning("状态 %s 无动画帧，fallback 到 idle 首帧", state)
            frames = [self.frames[STATE_IDLE][0]]

        self.frames[state] = frames
```

**关键点**：
- 必须 `convert("RGBA")` 处理透明
- `ImageTk.PhotoImage` 在 mainloop 线程内创建（即 _run 内调用 _load_frames，OK）
- self.frames 保留引用——GPT-5.5 容易写出"加载完返回，存到 self 但只存了路径"
- idle 缺失抛 FileNotFoundError；其他 fallback

### 易错点 W2-4：动画循环用 after，不要 sleep

```python
def _anim_loop(self) -> None:
    """动画帧循环（in GUI thread via after）。"""
    if self._closed or self.root is None:
        return
    try:
        state = self._safe_get_state()
        if state != self._current_anim_state:
            self.frame_idx = 0  # 状态切换时帧索引归零
            self._current_anim_state = state

        frames = self.frames[state]
        self.canvas.delete("anim")
        self.canvas.create_image(
            WINDOW_W // 2, WINDOW_H // 2 - 20,
            image=frames[self.frame_idx],
            tags="anim",
        )
        self.frame_idx = (self.frame_idx + 1) % len(frames)
    except Exception:
        get_app_logger(__name__).exception("动画循环异常")

    # 用 after 排队下一帧；不要 sleep（会阻塞 mainloop）
    if not self._closed and self.root is not None:
        self.root.after(ANIM_INTERVAL_MS, self._anim_loop)

def _safe_get_state(self) -> str:
    """安全读取状态，回调失败时返回 idle。"""
    try:
        s = self.state_provider()
        if s in (STATE_IDLE, STATE_SYNCING, STATE_PAUSED, STATE_ERROR):
            return s
    except Exception:
        get_app_logger(__name__).exception("state_provider 调用失败")
    return STATE_IDLE
```

**关键点**：
- `after(100, self_method)` 把方法排入 GUI 队列，100ms 后回调
- `sleep` 会阻塞 mainloop，导致界面卡顿
- 状态切换时 `frame_idx` 必须重置（否则可能越界）
- `_safe_get_state` 包一层防御：state_provider 抛异常时降级 idle

### 易错点 W2-5：overrideredirect 后窗口不响应 ALT+F4

```python
def _build_window(self) -> None:
    """创建窗口（在 GUI 线程内调）。"""
    self.root = tk.Tk()
    self.root.withdraw()  # 先隐藏，配置完再显示
    self.root.overrideredirect(True)
    self.root.attributes("-topmost", True)

    # alpha 透明：失败时降级
    try:
        self.root.attributes("-alpha", ALPHA)
    except tk.TclError:
        get_app_logger(__name__).warning("alpha 不支持，降级不透明")

    # toolwindow 让窗口不在任务栏显示（仅 Windows）
    try:
        self.root.attributes("-toolwindow", True)
    except tk.TclError:
        pass

    # 定位右下角
    sw = self.root.winfo_screenwidth()
    sh = self.root.winfo_screenheight()
    x = sw - WINDOW_W - MARGIN_RIGHT
    y = sh - WINDOW_H - MARGIN_BOTTOM
    self.root.geometry(f"{WINDOW_W}x{WINDOW_H}+{x}+{y}")

    # 不要绑 protocol("WM_DELETE_WINDOW")（overrideredirect 后无标题栏关闭按钮）
    # 但仍可绑 Escape 让用户能关闭（兜底，虽然 overrideredirect 后焦点处理特殊）
    self.root.bind("<Escape>", lambda e: self.close())

    self.canvas = tk.Canvas(
        self.root, width=WINDOW_W, height=WINDOW_H,
        highlightthickness=0, bg="white",
    )
    self.canvas.pack()

    self.root.deiconify()  # 显示
```

**关键点**：
- `withdraw → 配置 → deiconify`：避免初始化阶段窗口闪现
- alpha / toolwindow 用 try/except，不同显卡或 OS 可能不支持
- bind Escape 是兜底，不强求

### 易错点 W2-6：is_alive 判断窗口生命

```python
def is_alive(self) -> bool:
    if self._closed or self.root is None:
        return False
    # winfo_exists 在 root.destroy 后返回 False，即使 root 引用还在
    try:
        return bool(self.root.winfo_exists())
    except tk.TclError:
        return False
```

**关键点**：
- 不要只判 `self.root is not None`——destroy 后引用仍在但窗口已死
- `winfo_exists()` 是权威判定
- TclError 兜底（mainloop 完全停止后调 winfo_exists 抛错）

### 易错点 W2-7：stats_loop 异常处理

```python
def _stats_loop(self) -> None:
    if self._closed or self.root is None:
        return

    try:
        snapshot = self.stats_provider()
        text = f"今日同步：{snapshot.today_count} 个\n上次：{snapshot.last_sync or '—'}"
    except Exception:
        get_app_logger(__name__).exception("stats_provider 调用失败")
        text = "今日同步：—\n上次：—"

    try:
        self.canvas.delete("text")
        self.canvas.create_text(
            WINDOW_W // 2, WINDOW_H - 50,
            text=text, tags="text", font=TEXT_FONT,
            justify="center",
        )
    except tk.TclError:
        return  # canvas 已销毁

    if not self._closed and self.root is not None:
        self.root.after(STATS_INTERVAL_MS, self._stats_loop)
```

**关键点**：
- stats_provider 失败时显示占位符，不让循环死
- canvas 操作 try/except TclError（关闭过程中可能调用）

## 5. 验收标准

- [ ] `src/gui/float_window.py` 存在，含 `StatsSnapshot` 数据类 + `FloatWindow` 类（4 个公共方法）
- [ ] 模块级常量全部定义（STATE_*、WINDOW_W、WINDOW_H、ANIM_INTERVAL_MS、STATS_INTERVAL_MS、ALPHA、TEXT_FONT、MARGIN_RIGHT、MARGIN_BOTTOM）
- [ ] `src/gui/tray_app.py` 增补 `get_current_state()` 公共方法（不破坏已有测试）
- [ ] FloatWindow 不持有 manager；通过 callback 接收状态和统计
- [ ] anim_dir 缺失抛 FileNotFoundError
- [ ] anim_dir/idle/ 缺帧抛 FileNotFoundError
- [ ] 其他状态目录缺失或无帧 → fallback 到 idle 首帧 + logger.warning
- [ ] run_threaded() 启动 daemon GUI 线程，立即返回
- [ ] 重复 run_threaded() 不重复启动
- [ ] 窗口创建后 is_alive()=True，close 后 is_alive()=False
- [ ] close() 可从任意线程调用不抛异常
- [ ] close() 重复调用幂等
- [ ] 窗口位置在屏幕右下角（含 MARGIN_RIGHT/BOTTOM）
- [ ] 窗口尺寸 220×220
- [ ] 窗口无边框（overrideredirect=True）
- [ ] 窗口置顶（-topmost=True）
- [ ] alpha 设置失败时降级，不抛异常
- [ ] PhotoImage 引用保留在 self.frames（不会 GC）
- [ ] 动画用 after 调度，帧间隔 100ms
- [ ] 状态切换时 frame_idx 重置为 0
- [ ] 状态变化能从动画切换观察到（idle ↔ syncing ↔ paused ↔ error）
- [ ] state_provider 抛异常 → 降级 idle，不让循环死
- [ ] stats_provider 抛异常 → 显示占位符，不让循环死
- [ ] 文字格式 `今日同步：N 个\n上次：YYYY-MM-DD HH:MM:SS` 或 `—`
- [ ] 准备 4 个状态的占位帧（至少 idle/ 含 frame_0.png；其余可缺）
- [ ] `requirements.txt` 增补 `Pillow`（如该文件不存在则创建）
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行
- [ ] 无裸 print，无吞异常（所有 except 都 logger.exception）
- [ ] `pytest tests/unit/test_float_window.py -v` 全绿

## 6. 测试要点

### 单元测试 `tests/unit/test_float_window.py`

**注意**：tkinter 在无显示器环境（CI / headless）会失败。测试用 monkeypatch 替换 `tk.Tk` 等核心类为 mock；只测纯逻辑（状态切换、帧索引、close 幂等、callback 异常隔离）。

**测试用例**：
- StatsSnapshot 字段类型与默认行为
- FloatWindow(anim_dir 不存在) → FileNotFoundError
- FloatWindow(anim_dir 无 idle 子目录) → FileNotFoundError
- FloatWindow(anim_dir 有 idle 但无 frame_*.png) → FileNotFoundError
- 缺 syncing/ 目录 → 不抛错，logger.warning 一次
- _safe_get_state(provider 返回 "idle") → "idle"
- _safe_get_state(provider 返回 "weird") → "idle"（防御）
- _safe_get_state(provider raise) → "idle"
- _stats_loop 内 stats_provider raise → 不抛异常（用 mock canvas 验证 create_text 被调用且文字含 "—"）
- close() 在 run_threaded 前调用 → 不抛异常
- close() 重复调用 → 不抛
- is_alive() 在 close 后返回 False
- run_threaded 重复调用 → 第二次空操作（验证 thread 仅启动一次）
- 状态切换时 frame_idx 归零（mock _safe_get_state 返回不同值，验证 frame_idx）

### 手动测试 `tests/manual/float_window_smoke.py`

```python
# 1. 准备占位 PNG（用 Pillow 生成简单纯色帧）
# 2. 构造 FloatWindow，传入 lambda 模拟 state/stats
# 3. run_threaded 后窗口立即出现在右下角
# 4. 修改 state lambda 让其循环返回不同状态 → 观察动画切换
# 5. 等待 5 秒后调 close() → 窗口消失
```

### 注意

- 占位 PNG 生成代码（脚本内嵌）：用 Pillow 生成 4 个状态各 5 个 64x64 纯色帧
  - idle: 灰色
  - syncing: 蓝色（5 帧亮度递增模拟动画）
  - paused: 黄色
  - error: 红色
- 单元测试 mock 列表：`tk.Tk`、`tk.Canvas`、`PIL.Image.open`、`PIL.ImageTk.PhotoImage`
- `requirements.txt` 不存在则创建，内容至少：`Pillow>=10.0`、`pywin32`、`watchdog`、`send2trash`、`tomli_w`
- 单元测试在 headless 环境（无 DISPLAY）下不应失败——所有 tkinter 操作都被 mock

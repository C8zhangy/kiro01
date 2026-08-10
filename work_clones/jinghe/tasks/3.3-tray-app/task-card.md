# 任务卡：3.3 双击事件与图标状态轮询

> 规划者：planner-window
> 创建时间：2026-05-19 10:20:44
> 任务卡版本：3.3-v1
> 对应开发步骤：docs/dev-steps/03-stage3-gui.md 步骤 3.3
> 执行者：GPT-5.5（详尽风格）

## 1. 任务范围

做：实现 `src/gui/tray_app.py`（新增独立模块，不改 tray.py）—— `TrayApp` 类整合 `TrayIcon` + 状态轮询线程 + 双击切换悬浮窗占位。准备 4 个状态图标占位文件。编写单元测试 `tests/unit/test_tray_app.py` + 手动测试 `tests/manual/tray_app_smoke.py`。
不做：不实现真实悬浮窗（步骤 3.4）；不实现 manager 没有的方法（has_error/has_active_sync 改为基于 SyncStats 推导）；不集成到 main；不改动 tray.py 已有代码。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 3.1 | `TrayIcon(icon_path, tooltip, on_left_click, on_double_click, on_right_click)`，`set_icon(Path)`，`set_tooltip(str)`，`show()`，`run()`，`stop()`，`hide()`，`set_menu(menu)` |
| 3.2 | `TrayMenu(items)`、`MenuItem(...)`，由 TrayApp 构造默认菜单 |
| 2.9 | `SyncManager` 提供 `is_running() -> bool`、`get_stats() -> SyncStats`（字段：success / failed / skipped / today_count / last_sync）；**未提供** `has_error / has_active_sync` |
| 1.3 | `Config.get(key, default)` |
| 1.4 | `get_app_logger(name)` |

**重要约束（GPT-5.5 必读）**：
- 不要调用 `manager.has_error()` / `manager.has_active_sync()` —— 这两方法**不存在**
- 状态推导基于：`is_running()` + `get_stats()` 字段
- 推导规则见第 4.1 节专项 P3

## 3. 接口契约

```python
from __future__ import annotations
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from src.config import Config
from src.manager import SyncManager
from src.gui.tray import TrayIcon, TrayMenu, MenuItem
from src.logger import get_app_logger


# 状态字符串常量（不要用魔法字符串）
STATE_IDLE: str = "idle"
STATE_SYNCING: str = "syncing"
STATE_PAUSED: str = "paused"
STATE_ERROR: str = "error"

# 状态轮询周期（秒）
POLL_INTERVAL: float = 0.5

# 同步活动判定窗口（秒）：last_sync 距今 < 此值视为 syncing
SYNC_ACTIVE_WINDOW: float = 3.0


class TrayApp:
    """托盘应用整合层：TrayIcon + 状态轮询 + 默认菜单 + 双击占位。

    生命周期：构造 → run()（阻塞，内部调 TrayIcon.run）→ stop()（外部线程触发）
    """

    def __init__(
        self,
        manager: SyncManager,
        config: Config,
        icon_dir: Path,
        on_double_click: Optional[Callable[[], None]] = None,
    ) -> None:
        """
        Args:
            manager: 已 start 的 SyncManager 实例
            config: 已 load 的 Config 实例
            icon_dir: 4 个 ICO 所在目录（应含 idle.ico / syncing.ico / paused.ico / error.ico）
            on_double_click: 双击回调；None 时使用内置占位（仅打日志）
        Raises:
            FileNotFoundError: icon_dir 下缺少必需的 ICO 文件（fallback 至 idle.ico；idle.ico 也缺则抛错）
        """

    def run(self) -> None:
        """启动托盘和状态轮询。

        步骤：
        1. 启动状态轮询后台线程（daemon=True）
        2. icon.show() 注册托盘
        3. icon.set_menu(self._menu)
        4. icon.run()（阻塞当前线程直到 stop）

        Raises: RuntimeError: 重复 run
        """

    def stop(self) -> None:
        """请求停止（线程安全）。

        步骤：设 stop_flag → icon.stop() → icon.hide()。
        重复 stop 是空操作。
        """

    def _compute_state(self) -> str:
        """从 manager 推导当前状态。

        规则（按优先级）：
        1. not is_running() → STATE_PAUSED
        2. stats.failed > self._last_seen_failed → STATE_ERROR
        3. last_sync 距今 < SYNC_ACTIVE_WINDOW → STATE_SYNCING
        4. otherwise → STATE_IDLE

        Returns: 4 个状态常量之一
        """

    def _icon_path_for(self, state: str) -> Path:
        """状态 → ICO 路径（不存在时 fallback 到 idle.ico）。"""

    def _tooltip_for(self, state: str) -> str:
        """状态 → tooltip 文本（含计数）。

        模板：
        - idle: "镜合 — 运行中"
        - syncing: "镜合 — 正在同步（成功 N / 失败 M）"
        - paused: "镜合 — 已暂停"
        - error: "镜合 — 有错误（失败 M），点击查看"
        """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 新建 tray_app.py 而非扩展 tray.py | 独立文件 | 1) tray.py 已 ~250 行接近上限 2) TrayApp 是上层整合，不属于 GUI 原语 | 不要 import 循环：tray_app 依赖 tray，反之不行 |
| 双击直接转回调 | dev-steps 已说"不需要单击行为" | 简化：双击 = 切换悬浮窗 | TrayIcon 的 _defer_left_click 仍存在但实际无用；不要在 TrayApp 里禁用它 |
| 状态推导用 SyncStats | 不调 has_error/has_active_sync（不存在） | 适配 2.9 实际接口 | 用 last_sync 字符串解析时间——必须用 utils.timestamp.parse_str 而非自己 strptime |
| 错误判定增量 | 记 `_last_seen_failed`，stats.failed 增加才报 ERROR | 避免历史失败永久卡在 error 状态 | 首次轮询时 _last_seen_failed = stats.failed（不报错） |
| 同步活动判定 | last_sync 距今 < 3 秒 | 业务接口没有"当前正在同步"标志，只能用最近活动近似 | last_sync 为空字符串时跳过此判定；不要 strptime("") 抛异常 |
| 轮询间隔 0.5 秒 | dev-steps 规定 | CPU 友好 | sleep(POLL_INTERVAL) 不是 sleep(0.5)（用常量） |
| 状态变化才更新图标 | last_state 比对 | dev-steps 第 ⑦ 节"频繁切换图标会闪烁" | 必须用 last_state 字段，不能每次都 set_icon |
| 状态轮询线程 daemon=True | dev-steps 第 ⑦ 节明确 | 程序能正常退出 | daemon=True 必须设；普通线程会挂住 stop |
| 默认菜单 | TrayApp 内构造一个最小可用菜单（仅"退出"） | 完整 11 项菜单是 3.5+ 阶段填充，本步骤只需"退出"+ 占位 | 不要构造完整 11 项（依赖未实现的 Config 字段切换） |
| ICO 缺失 fallback | _icon_path_for 缺 idle 抛错；缺其他状态 ICO 时返回 idle.ico | 让程序能跑起来 | 不要 silent fail；缺失时 logger.warning 记一次 |

## 4.1 易错点详解

### 易错点 G2：轮询线程的 stop_flag 必须用 Event

```python
def __init__(self, ...):
    self._stop_flag = threading.Event()
    self._poll_thread: Optional[threading.Thread] = None

def _status_poll_loop(self) -> None:
    """轮询线程主循环（daemon thread 内运行）。"""
    log = get_app_logger(__name__)
    last_state: Optional[str] = None
    self._last_seen_failed = self.manager.get_stats().failed  # 基线

    while not self._stop_flag.is_set():
        try:
            state = self._compute_state()
            if state != last_state:
                self._apply_state(state)
                last_state = state
        except Exception:
            log.exception("状态轮询循环异常")
        # 用 Event.wait 替代 sleep，stop 时立即响应
        if self._stop_flag.wait(POLL_INTERVAL):
            break

def _apply_state(self, state: str) -> None:
    """应用状态：切换图标 + tooltip。"""
    self.icon.set_icon(self._icon_path_for(state))
    self.icon.set_tooltip(self._tooltip_for(state))

def stop(self) -> None:
    if self._stopped:
        return
    self._stop_flag.set()
    self.icon.stop()
    self.icon.hide()
    if self._poll_thread is not None and self._poll_thread.is_alive():
        self._poll_thread.join(timeout=2.0)
    self._stopped = True
```

**关键点**：
- 不要 `self._stop = False` 普通布尔；跨线程不可见
- 用 `_stop_flag.wait(POLL_INTERVAL)` 替代 `time.sleep`，stop 时立即唤醒
- `_apply_state` 内只调 TrayIcon 公共 API，不直接操作 hicon
- 轮询线程内任何异常必须 `logger.exception` 后继续，不能让线程死掉

### 易错点 G3：ICO 文件缺失的资源管理

```python
ICON_FILES: dict[str, str] = {
    STATE_IDLE: "idle.ico",
    STATE_SYNCING: "syncing.ico",
    STATE_PAUSED: "paused.ico",
    STATE_ERROR: "error.ico",
}

def __init__(self, ..., icon_dir: Path, ...):
    self.icon_dir = icon_dir
    # 启动时校验：idle.ico 必须存在，其他可缺（fallback 到 idle）
    idle_path = icon_dir / ICON_FILES[STATE_IDLE]
    if not idle_path.exists():
        raise FileNotFoundError(f"idle.ico 必须存在于 {icon_dir}")
    # 缺失的图标记录 warning
    log = get_app_logger(__name__)
    self._missing_icons: set[str] = set()
    for state, fname in ICON_FILES.items():
        if state == STATE_IDLE:
            continue
        if not (icon_dir / fname).exists():
            log.warning("缺少状态图标 %s，将 fallback 到 idle.ico", fname)
            self._missing_icons.add(state)

def _icon_path_for(self, state: str) -> Path:
    if state in self._missing_icons or state not in ICON_FILES:
        return self.icon_dir / ICON_FILES[STATE_IDLE]
    return self.icon_dir / ICON_FILES[state]
```

**关键点**：
- 启动时校验关键资源，**只有 idle.ico 缺失才抛 FileNotFoundError**（业务关键）
- 其他 ICO 缺失只记 warning，业务可降级运行
- 不要在 _icon_path_for 内每次都 .exists() 检查（启动时一次即可，避免每 0.5 秒 stat）

### 易错点 W1：set_icon 必须用 NIM_MODIFY，不能删除重建

dev-steps 第 ⑦ 节：**频繁切换图标用 NIM_DELETE+NIM_ADD 会让图标位置跳动**。

```python
# ✅ TrayIcon.set_icon 已在 3.1 实现
# 内部用 Shell_NotifyIcon(NIM_MODIFY, nid)，TrayApp 不需要关心实现

# ❌ 不要在 TrayApp 里写：
def _switch_icon(self, state):
    self.icon.hide()
    self.icon.show()  # 这会让图标位置跳动！

# ✅ 直接用 TrayIcon 已有的 set_icon
def _apply_state(self, state):
    self.icon.set_icon(self._icon_path_for(state))
```

### 易错点专项 P1：last_sync 时间解析

`SyncStats.last_sync` 是 `YYYY-MM-DD HH:MM:SS` 字符串（来自 now_str），可能是空串。

```python
from src.utils.timestamp import parse_str
from datetime import datetime

def _is_recently_active(self, last_sync: str) -> bool:
    """判断 last_sync 距今 < SYNC_ACTIVE_WINDOW 秒。"""
    if not last_sync:
        return False
    try:
        last_dt = parse_str(last_sync)  # 1.2.5 提供
    except ValueError:
        # 数据损坏：保守返回 False，记 warning
        get_app_logger(__name__).warning(
            "last_sync 格式异常: %s", last_sync,
        )
        return False
    elapsed = (datetime.now() - last_dt).total_seconds()
    return 0 <= elapsed < SYNC_ACTIVE_WINDOW
```

**关键点**：
- 必须用 `parse_str`（项目统一时间解析），不要自己写 `strptime`
- 空字符串场景必须显式处理（首次启动 last_sync = ""）
- ValueError 不冒泡，降级返回 False
- `elapsed >= 0` 防御未来时间（系统时钟回拨）

### 易错点专项 P2：状态推导优先级（不能颠倒）

```python
def _compute_state(self) -> str:
    if not self.manager.is_running():
        return STATE_PAUSED  # 优先级 1：暂停状态压制其他

    stats = self.manager.get_stats()

    # 优先级 2：错误检测（增量）
    if stats.failed > self._last_seen_failed:
        self._last_seen_failed = stats.failed
        return STATE_ERROR

    # 优先级 3：活动判定
    if self._is_recently_active(stats.last_sync):
        return STATE_SYNCING

    # 优先级 4：默认空闲
    return STATE_IDLE
```

**关键点**：
- **顺序不能颠倒**：暂停优先（用户主动操作压制错误显示）；错误优先于同步中（让用户先看到问题）
- `_last_seen_failed` 在错误判定时**必须更新**（否则永久卡在 error）
- `_last_seen_failed` 初始化在 `_status_poll_loop` 开头（不在 `__init__`，避免 mock manager 时 stats 还没准备好）

### 易错点专项 P3：双击切换悬浮窗占位（3.4 才有真窗口）

```python
def _on_double_click(self) -> None:
    """双击切换悬浮窗显示/隐藏。

    3.3 阶段悬浮窗未实现，调用外部传入的 on_double_click 占位回调。
    3.4 实现后由 main 注入真实窗口的 toggle 函数。
    """
    if self._user_on_double_click is not None:
        # 用 TrayIcon 的 _safe_call 隔离回调异常（已在 3.1 实现）
        self.icon._safe_call(self._user_on_double_click)
    else:
        get_app_logger(__name__).info("双击触发（悬浮窗未实现，占位）")
```

**关键点**：
- 不要在 TrayApp 内创建悬浮窗实例（属于 3.4 范畴）
- 借用 TrayIcon._safe_call 不是越权——TrayApp 持有 icon 实例
- 默认行为是 logger.info（不要用 print）
- 双击通过 TrayIcon 构造时 `on_double_click=self._on_double_click` 注入

### 易错点专项 P4：默认菜单只放"退出"避免依赖未实现接口

```python
def _build_default_menu(self) -> TrayMenu:
    """构造最小可用菜单。

    完整 11 项菜单依赖 Config 切换、SyncManager 暂停等业务接口。
    本步骤只放 1 项："退出"。
    """
    items = [
        MenuItem(label="镜合", enabled=False),
        MenuItem(separator=True),
        MenuItem(label="退出", callback=self._on_exit),
    ]
    return TrayMenu(items)

def _on_exit(self) -> None:
    """退出菜单回调：触发 stop。"""
    get_app_logger(__name__).info("用户从菜单退出")
    threading.Thread(target=self.stop, daemon=True).start()
```

**关键点**：
- 不要构造完整 11 项菜单（依赖未实现）
- 退出回调**不要直接调 self.stop()**（会在消息循环线程内 join 自己 → 死锁）
- 用独立 daemon 线程触发 stop

## 5. 验收标准

- [ ] `src/gui/tray_app.py` 存在；`TrayApp` 类含 3 个公共方法（`__init__/run/stop`）
- [ ] 模块级常量 `STATE_IDLE/SYNCING/PAUSED/ERROR`、`POLL_INTERVAL`、`SYNC_ACTIVE_WINDOW`、`ICON_FILES` 全部定义
- [ ] `__init__` 缺 idle.ico 抛 FileNotFoundError
- [ ] `__init__` 缺其他 ICO 仅 logger.warning，不抛错
- [ ] 重复 run() 抛 RuntimeError
- [ ] 重复 stop() 不抛异常
- [ ] _compute_state 返回 4 状态常量之一，从不返回其他值
- [ ] _compute_state 优先级正确：paused > error > syncing > idle
- [ ] _compute_state 在 stats.failed 增加时返回 STATE_ERROR 且更新 _last_seen_failed
- [ ] _compute_state 在 last_sync 为空字符串时不抛 ValueError
- [ ] _compute_state 在 last_sync 格式异常时返回 IDLE 且记 warning
- [ ] _icon_path_for 缺失图标 fallback 到 idle.ico
- [ ] _tooltip_for 4 个状态都返回非空字符串
- [ ] 状态变化才调 set_icon（用 last_state 比对）
- [ ] 轮询线程 daemon=True
- [ ] 轮询线程用 `_stop_flag.wait(POLL_INTERVAL)`，不用 `time.sleep`
- [ ] 轮询循环内任何异常被 logger.exception 捕获，线程不死
- [ ] 默认菜单仅含"镜合"标题 + 分隔线 + "退出"3 项
- [ ] "退出"回调通过独立线程调 stop（避免死锁）
- [ ] 双击通过 TrayIcon 构造时 `on_double_click=self._on_double_click` 注入
- [ ] 双击占位行为：on_double_click 为 None 时仅记 info 日志；非 None 时通过 _safe_call 调
- [ ] 准备 4 个占位 ICO（idle/syncing/paused/error）放 `assets/icons/`，可全用 idle.ico 复制
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行
- [ ] 无裸 print，无吞异常
- [ ] `pytest tests/unit/test_tray_app.py -v` 全绿

## 6. 测试要点

### 单元测试 `tests/unit/test_tray_app.py`（用 mock 替代 SyncManager 和 win32）

**SyncManager mock 工厂**（每个测试自己造）：
```python
@dataclass
class FakeStats:
    success: int = 0
    failed: int = 0
    skipped: int = 0
    today_count: int = 0
    last_sync: str = ""

class FakeManager:
    def __init__(self):
        self._running = True
        self._stats = FakeStats()
    def is_running(self): return self._running
    def get_stats(self): return self._stats
```

**测试用例**：
- 缺 idle.ico → FileNotFoundError
- 缺 syncing.ico/paused.ico/error.ico → 不抛错，记 warning
- _compute_state(running=False) → STATE_PAUSED
- _compute_state(stats.failed=1, baseline=0) → STATE_ERROR；再次调用 baseline=1 → IDLE（基线已更新）
- _compute_state(last_sync=now_str()) → STATE_SYNCING
- _compute_state(last_sync="") → IDLE（不抛异常）
- _compute_state(last_sync="bad-format") → IDLE，logger 有 warning
- _compute_state 优先级：is_running=False + last_sync=now_str() → PAUSED（不是 SYNCING）
- _icon_path_for("syncing") 缺 syncing.ico → 返回 idle.ico 路径
- _icon_path_for("unknown") → 返回 idle.ico
- _tooltip_for 4 状态各返回非空字符串
- 重复 run() → RuntimeError
- stop() 重复 → 不抛
- 状态变化才调 icon.set_icon：构造 mock icon 记录 set_icon 调用次数；连续两次相同 state → 仅 1 次 set_icon
- _on_double_click(on_dc=None) → 仅 logger.info
- _on_double_click(on_dc=callable) → callable 被调一次
- _on_double_click(on_dc=raise) → 不抛异常（_safe_call 隔离）
- 默认菜单只有 3 项（包括退出）
- 退出菜单回调不阻塞调用线程（用 timer 模拟 stop 慢，验证回调立即返回）

### 手动测试 `tests/manual/tray_app_smoke.py`

```python
# 构造真实 Config + 真实 SyncManager + TrayApp
# 1. 启动后图标 idle
# 2. mock 一个文件复制（手动触发 stats.failed 增加）→ 图标变 error
# 3. 双击 → 控制台打印 "[双击触发]"
# 4. 右键菜单 → 看到"退出"
# 5. 点击退出 → 进程退出无残留
```

### 注意

- 测试用 monkeypatch 替换 `win32gui.Shell_NotifyIcon` 等 API（与 3.1/3.2 测试相同模式）
- ICO 占位：可直接复制 `assets/icons/idle.ico` 4 份重命名为 syncing/paused/error
- _stop_flag.wait(0.5) 测试中可 monkeypatch POLL_INTERVAL=0.05 加速
- FakeManager 必须放测试文件内，不污染生产代码

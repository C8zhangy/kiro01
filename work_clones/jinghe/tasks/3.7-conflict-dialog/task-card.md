# 任务卡：3.7 冲突选择弹窗

> 规划者：planner-window
> 创建时间：2026-05-19 15:25:47
> 任务卡版本：3.7-v1
> 对应开发步骤：docs/dev-steps/03-stage3-gui.md 步骤 3.7
> 执行者：GPT-5.5（详尽风格）

## 1. 任务范围

做：在 `src/gui/dialogs.py` 追加 `ConflictDialog` 类 + `make_conflict_callback()` 工厂函数；编写单元测试 `tests/unit/test_conflict_dialog.py` + 手动测试 `tests/manual/conflict_dialog_smoke.py`。
不做：不修改 ConflictResolver（2.6）；不修改 manager；不实现"对此次同步所有冲突应用"的持久化（仅闭包内存态）。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.6 | `ConflictInfo(rel_path, file_a, file_b, meta_a, meta_b, reason)`；`Resolution(Enum): KEEP_A / KEEP_B / KEEP_BOTH / SKIP` |
| 3.3 | `TrayApp` 持有 `icon.run()` 所在的 GUI 主循环（消息泵）；`make_conflict_callback` 需要引用到 GUI 主循环的 `root`（通过参数注入） |
| 1.4 | `get_app_logger(name)` |
| 1.2.5 | `from_epoch(mtime) -> str`（将 FileMetadata.mtime 转可读时间） |

无新依赖。

**重要约束**：
- `make_conflict_callback` 被设计为"注入到 ConflictResolver 的 ask_callback"
- 该 callback 在 **worker 线程** 被调用，但弹窗必须在 **GUI 线程** 显示
- 通信机制：`queue.Queue` + `root.after(0, ...)`
- 30 分钟超时自动返回 SKIP

## 3. 接口契约

```python
from __future__ import annotations
import queue
import threading
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Callable, Optional

from src.core.conflict import ConflictInfo, Resolution
from src.utils.timestamp import from_epoch
from src.logger import get_app_logger


# 超时（秒）
CONFLICT_TIMEOUT_S: float = 1800.0  # 30 分钟


class ConflictDialog:
    """冲突选择弹窗（模态，在 GUI 线程中使用）。

    不要直接从 worker 线程实例化！由 make_conflict_callback 通过 after(0, ...) 调度。
    """

    WINDOW_TITLE: str = "文件冲突"
    WINDOW_SIZE: str = "420x320"

    def __init__(
        self,
        conflict: ConflictInfo,
        parent: tk.Tk,
        result_queue: "queue.Queue[Resolution]",
    ) -> None:
        """
        Args:
            conflict: 冲突详情
            parent: GUI 主窗口（after 的发起者）
            result_queue: 把用户选择放入此队列（worker 线程在另一头等）
        """

    def show(self) -> None:
        """创建并显示弹窗。

        弹窗关闭后自动把 Resolution 放入 result_queue。
        不阻塞（不用 wait_window；worker 端通过 queue.get 阻塞）。
        """


def make_conflict_callback(
    gui_root: tk.Tk,
) -> Callable[[ConflictInfo], Resolution]:
    """生成线程安全的冲突回调（注入给 ConflictResolver.ask_callback）。

    特性：
    - worker 线程调用此 callback 时阻塞等待用户选择
    - 弹窗在 GUI 线程创建
    - 同一时刻最多一个弹窗（Lock 排队）
    - 30 分钟超时自动 SKIP
    - "应用相同选择"生效期间直接返回缓存结果

    Args:
        gui_root: tkinter 主窗口（需在 mainloop 中）

    Returns:
        Callable[[ConflictInfo], Resolution]，可直接传给 ConflictResolver
    """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 跨线程通信 | queue.Queue(1) + root.after(0, ...) | 标准 tkinter 跨线程模式 | 不能在 worker 线程直接 tk.Toplevel，会 segfault |
| 同时只一个弹窗 | threading.Lock 保护 callback 入口 | 多个冲突可能同时到，排队一个个弹 | Lock 必须在 queue.get **之前** 获取，之后释放 |
| 超时 30 分钟 | queue.get(timeout=1800) → except Empty → SKIP | 用户长时间不响应不能永久阻塞 worker | 超时必须记 WARNING 日志 |
| "应用相同选择" | 闭包内 `_apply_to_all: Optional[Resolution]` | 内存态，每次同步任务结束清空 | 清空时机由调用方负责（reset_apply_to_all 函数） |
| 弹窗不用 wait_window | worker 端用 queue.get 阻塞，弹窗端 destroy 后 put 结果 | 避免两个 wait_window 嵌套死锁 | 弹窗 put 结果后立即 destroy，不能反过来 |
| ConflictDialog 不用 grab_set | 允许用户在弹窗出现时操作托盘菜单 | grab_set 会锁住整个 app（含托盘） | 用户可能点菜单暂停同步——允许的 |
| 显示信息 | rel_path + 双方 size + mtime（用 from_epoch 转可读） | dev-steps 布局 | mtime 是 float（Unix 时间戳），必须转换 |

## 4.1 易错点详解

### 易错点 G2-C1：make_conflict_callback 完整骨架（最关键）

```python
def make_conflict_callback(
    gui_root: tk.Tk,
) -> Callable[[ConflictInfo], Resolution]:
    """工厂函数，返回线程安全的 callback。"""
    log = get_app_logger(__name__)

    # 闭包状态
    _lock = threading.Lock()
    _apply_to_all: list = [None]  # list 包一层让闭包能修改

    def reset_apply_to_all() -> None:
        """每次同步任务结束时调用，清空"应用相同选择"缓存。"""
        _apply_to_all[0] = None

    def callback(info: ConflictInfo) -> Resolution:
        """被 ConflictResolver 在 worker 线程调用。"""

        # 1. 检查"应用相同选择"缓存
        if _apply_to_all[0] is not None:
            return _apply_to_all[0]

        # 2. 排队（同时只一个弹窗）
        with _lock:
            # 再次检查（可能在排队时被前一个弹窗设置了"应用全部"）
            if _apply_to_all[0] is not None:
                return _apply_to_all[0]

            # 3. 通过 queue 跨线程通信
            result_q: queue.Queue[Resolution] = queue.Queue(1)

            # 4. 排入 GUI 线程
            try:
                gui_root.after(0, _show_in_gui, info, result_q)
            except tk.TclError:
                # GUI 已关闭
                log.warning("GUI 已关闭，冲突自动 SKIP: %s", info.rel_path)
                return Resolution.SKIP

            # 5. 阻塞等待用户选择
            try:
                result = result_q.get(timeout=CONFLICT_TIMEOUT_S)
            except queue.Empty:
                log.warning("冲突弹窗超时（30 分钟），自动 SKIP: %s", info.rel_path)
                result = Resolution.SKIP

            return result

    def _show_in_gui(info: ConflictInfo, result_q: queue.Queue) -> None:
        """在 GUI 线程执行：创建弹窗。"""
        dialog = ConflictDialog(info, gui_root, result_q, _apply_to_all)
        dialog.show()

    # 暴露 reset 函数供外部清空
    callback.reset_apply_to_all = reset_apply_to_all  # type: ignore
    return callback
```

**关键点**：
- **`_lock` 保证同一时刻只有一个弹窗**：多个 worker 并发冲突排队
- **`_apply_to_all[0]`** 用 list 包一层让闭包能写（Python 闭包不能直接赋值外层变量）
- **`gui_root.after(0, ...)`** 把弹窗创建排入 GUI 线程——**绝不能**在 worker 线程直接创建 tk 控件
- **`result_q.get(timeout=1800)`** 阻塞 worker 等用户选择；超时返回 SKIP
- **TclError 兜底**：如果 GUI 已关闭（用户退出），after 会抛 TclError → 返回 SKIP
- **reset_apply_to_all 挂在函数对象上**：调用方用 `callback.reset_apply_to_all()` 清空

### 易错点 G2-C2：ConflictDialog 弹窗（不用 wait_window，用 queue put）

```python
class ConflictDialog:
    def __init__(self, conflict, parent, result_queue, apply_to_all_ref):
        self._conflict = conflict
        self._parent = parent
        self._result_queue = result_queue
        self._apply_to_all_ref = apply_to_all_ref  # list[Optional[Resolution]]
        self._apply_all_var = tk.BooleanVar(value=False)

    def show(self) -> None:
        self._window = tk.Toplevel(self._parent)
        self._window.title(self.WINDOW_TITLE)
        self._window.geometry(self.WINDOW_SIZE)
        self._window.resizable(False, False)
        self._window.protocol("WM_DELETE_WINDOW", self._on_skip)

        self._build_ui()
        # 注意：不调 wait_window！不阻塞 GUI 线程。
        # worker 线程通过 result_queue.get 阻塞。

    def _on_choice(self, resolution: Resolution) -> None:
        """按钮回调：用户做出选择。"""
        # 如果勾选了"应用相同选择"
        if self._apply_all_var.get():
            self._apply_to_all_ref[0] = resolution

        # 先 put 结果（解除 worker 阻塞），再 destroy 窗口
        self._result_queue.put(resolution)
        self._window.destroy()

    def _on_skip(self) -> None:
        """关闭按钮 = SKIP。"""
        self._result_queue.put(Resolution.SKIP)
        self._window.destroy()

    def _build_ui(self) -> None:
        f = ttk.Frame(self._window, padding=15)
        f.pack(fill="both", expand=True)

        c = self._conflict
        # 文件路径
        ttk.Label(f, text=f"文件：{c.rel_path}", font=("微软雅黑", 10, "bold")).pack(anchor="w")
        ttk.Separator(f).pack(fill="x", pady=8)

        # A 端信息
        a_time = from_epoch(c.meta_a.mtime)
        ttk.Label(f, text=f"A 端：{c.file_a}").pack(anchor="w")
        ttk.Label(f, text=f"  大小：{self._fmt(c.meta_a.size)}    修改：{a_time}").pack(anchor="w")

        ttk.Label(f, text="").pack()  # 空行

        # B 端信息
        b_time = from_epoch(c.meta_b.mtime)
        ttk.Label(f, text=f"B 端：{c.file_b}").pack(anchor="w")
        ttk.Label(f, text=f"  大小：{self._fmt(c.meta_b.size)}    修改：{b_time}").pack(anchor="w")

        ttk.Label(f, text="").pack()

        # 按钮
        btn_frame = ttk.Frame(f)
        btn_frame.pack(fill="x", pady=10)
        ttk.Button(btn_frame, text="保留 A", command=lambda: self._on_choice(Resolution.KEEP_A)).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="保留 B", command=lambda: self._on_choice(Resolution.KEEP_B)).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="都保留(改名)", command=lambda: self._on_choice(Resolution.KEEP_BOTH)).pack(side="left", padx=5)

        # 复选框
        ttk.Checkbutton(
            f, text="对此次同步中的所有冲突应用相同选择",
            variable=self._apply_all_var,
        ).pack(anchor="w", pady=5)

    @staticmethod
    def _fmt(size_bytes: int) -> str:
        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        elif size_bytes < 1024 * 1024 * 1024:
            return f"{size_bytes / (1024*1024):.1f} MB"
        return f"{size_bytes / (1024*1024*1024):.1f} GB"
```

**关键点**：
- **不用 wait_window**——这个弹窗不阻塞 GUI 线程；worker 端自己通过 queue 阻塞
- **先 put 再 destroy**——顺序不能反！反过来 worker 可能先收到结果尝试继续工作，但弹窗还没关闭（UI 残留）
- `_apply_to_all_ref` 是 list 引用（闭包共享），设置后所有后续 callback 直接命中缓存
- `protocol("WM_DELETE_WINDOW", _on_skip)` → × 按钮不崩溃，返回 SKIP

### 易错点 G2-C3：mtime 转可读时间（不要自己 strftime）

```python
from src.utils.timestamp import from_epoch

# 在 _build_ui 中：
a_time = from_epoch(c.meta_a.mtime)  # 返回 "YYYY-MM-DD HH:MM:SS" 字符串
```

**关键点**：
- `FileMetadata.mtime` 是 float（Unix 时间戳秒数）
- **用项目统一的 `from_epoch`**，不要自己 `datetime.fromtimestamp(...).strftime(...)`
- 负数 mtime → from_epoch 抛 ValueError → 在 _build_ui 中 try/except 显示 "未知时间"

### 易错点 G2-C4：_apply_to_all 闭包变量修改

```python
# ❌ 错的（Python 闭包不能直接赋值外层变量）
_apply_to_all = None

def callback(info):
    _apply_to_all = resolution  # 这创建了局部变量！

# ✅ 对的（用 list 包一层）
_apply_to_all: list = [None]

def callback(info):
    _apply_to_all[0] = resolution  # 修改 list 元素，不创建新局部
```

**关键点**：
- Python 2/3 通病：闭包内赋值外层变量需要 nonlocal（3.x）或 list/dict 包一层
- 用 `list[0]` 模式最兼容、最不容易犯错

## 5. 验收标准

- [ ] `ConflictDialog` 追加在 `src/gui/dialogs.py`（或因行数超拆到 `src/gui/conflict_dialog.py`）
- [ ] `make_conflict_callback(gui_root)` 工厂函数存在，返回 `Callable[[ConflictInfo], Resolution]`
- [ ] 常量 `CONFLICT_TIMEOUT_S = 1800.0` 定义
- [ ] 所有公共 API 有 docstring + 类型注解
- [ ] 弹窗显示 rel_path、双方 file_a/file_b 路径、size（人类可读）、mtime（YYYY-MM-DD HH:MM:SS）
- [ ] 三个按钮分别返回 KEEP_A / KEEP_B / KEEP_BOTH
- [ ] × 按钮返回 SKIP
- [ ] 从 worker 线程调 callback → 弹窗在 GUI 线程弹出（不 segfault）
- [ ] callback 30 分钟超时 → 返回 SKIP + 记 WARNING
- [ ] GUI 已关闭时 callback 不抛异常（TclError 捕获 → SKIP）
- [ ] 同时多个冲突排队：Lock 保证只有一个弹窗可见
- [ ] "应用相同选择"勾选后下次 callback 直接返回缓存（不弹窗）
- [ ] reset_apply_to_all() 能清空缓存
- [ ] 结果先 put 再 destroy（顺序正确）
- [ ] _apply_to_all 用 list[0] 模式（不用 nonlocal）
- [ ] mtime 用 from_epoch 转换（不自己 strftime）
- [ ] from_epoch 负数 mtime → 弹窗显示"未知时间"不崩
- [ ] 文件 ≤ 300 行（如超拆文件）
- [ ] 方法 ≤ 50 行
- [ ] 无裸 print，无吞异常
- [ ] `pytest tests/unit/test_conflict_dialog.py -v` 全绿

## 6. 测试要点

### 单元测试（mock tkinter + mock queue）

- make_conflict_callback：_apply_to_all[0]=KEEP_A 时 callback 立即返回 KEEP_A（不弹窗）
- make_conflict_callback：_apply_to_all[0]=None 时 callback 调 gui_root.after 一次
- make_conflict_callback：gui_root.after 抛 TclError → 返回 SKIP
- make_conflict_callback：queue.get 超时 → 返回 SKIP
- make_conflict_callback：Lock 保证同时只进一个 callback（用两个线程并发测试）
- reset_apply_to_all：调用后 _apply_to_all[0] == None
- ConflictDialog._on_choice(KEEP_A)：result_queue 收到 KEEP_A + window.destroy 被调
- ConflictDialog._on_choice(KEEP_B) + apply_all=True → _apply_to_all_ref[0] == KEEP_B
- ConflictDialog._on_skip：result_queue 收到 SKIP
- ConflictDialog._fmt(0) → "0 B"
- ConflictDialog._fmt(1048576) → "1.0 MB"
- from_epoch 负值 → _build_ui 不崩（try/except 显示占位文本）

### 手动测试 `tests/manual/conflict_dialog_smoke.py`

```python
# 1. 创建 Tk mainloop
# 2. 构造 make_conflict_callback(root)
# 3. 在后台线程调用 callback（模拟 worker）
# 4. 观察弹窗弹出
# 5. 点击"保留 A" → 后台线程打印结果
# 6. 再次触发 callback + 勾选"应用相同" → 第三次 callback 不弹窗
```

### 注意

- 单元测试 mock：`tk.Tk`、`tk.Toplevel`、`ttk.*`、`gui_root.after`
- callback Lock 测试：用 threading.Barrier 或 sleep 保证两个线程同时调 callback
- dialogs.py 如果三个弹窗加起来超 300 行（很可能），拆 `conflict_dialog.py`
- 手动测试必须真实 mainloop（弹窗需要真 GUI 才能渲染）

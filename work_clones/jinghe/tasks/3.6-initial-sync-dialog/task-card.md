# 任务卡：3.6 首次同步策略弹窗

> 规划者：planner-window
> 创建时间：2026-05-19 14:32:45
> 任务卡版本：3.6-v1
> 对应开发步骤：docs/dev-steps/03-stage3-gui.md 步骤 3.6
> 执行者：GPT-5.5（详尽风格）

## 1. 任务范围

做：在 `src/gui/dialogs.py` 追加 `InitialSyncDialog` 类；编写单元测试 `tests/unit/test_initial_sync_dialog.py`（mock tkinter） + 手动测试 `tests/manual/initial_sync_smoke.py`。
不做：不修改 manager；不实现实际首次同步执行逻辑（manager.add_pair 的 initial_sync_done 逻辑已在 2.9 实现）；不做进度条（进度在 tooltip 体现，3.3 已做）；不做跳过统计功能（v1 简化：扫描完才能选）。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.2 | `FolderScanner(root, ExcludeFilter([])).scan_iter() -> Iterator[FileMetadata]`（用于快速统计文件数+总大小） |
| 2.1 | `ExcludeFilter([])` 空模式（预扫描不排除） |
| 3.5 | `FolderPairDialog` 调新增后弹此弹窗 → 但本步骤不改 3.5 代码；由 main 层编排 |
| 1.4 | `get_app_logger(name)` |

无新依赖。

**重要约束**：
- `InitialSyncDialog` 是纯 UI 弹窗，只返回用户选择的策略字符串
- 不启动同步（由调用方拿到策略后决定下一步）
- 预扫描在后台线程，通过 `root.after` 把结果传回 GUI 线程更新

## 3. 接口契约

```python
from __future__ import annotations
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Optional

from src.core.filter import ExcludeFilter
from src.core.comparator import FolderScanner
from src.logger import get_app_logger


# 策略字符串常量
STRATEGY_A_TO_B: str = "a_to_b"
STRATEGY_B_TO_A: str = "b_to_a"
STRATEGY_UNION: str = "union"

# 二次确认阈值（B 端多余文件数）
CONFIRM_DELETE_THRESHOLD: int = 100


class InitialSyncDialog:
    """首次同步策略选择弹窗（模态）。

    用法：
        dialog = InitialSyncDialog(folder_a, folder_b, parent=root_or_none)
        result = dialog.show()  # 阻塞
        # result: "a_to_b" / "b_to_a" / "union" / None（取消）
    """

    WINDOW_TITLE: str = "首次同步策略"
    WINDOW_SIZE: str = "480x380"

    def __init__(
        self,
        folder_a: Path,
        folder_b: Path,
        parent: Optional[tk.Tk] = None,
    ) -> None:
        """
        Args:
            folder_a: A 文件夹绝对路径（已确认存在）
            folder_b: B 文件夹绝对路径（已确认存在）
            parent: 父窗口；None 时创建隐藏 Tk
        """

    def show(self) -> Optional[str]:
        """弹出模态弹窗，阻塞直到用户操作。

        Returns:
            STRATEGY_A_TO_B / STRATEGY_B_TO_A / STRATEGY_UNION / None（取消）
        """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 模态 + 返回值 | show 内 grab_set + wait_window，返回 self._result | 调用方需要结果才能决定下一步 | self._result 在 __init__ 初始化为 None；确定时赋值 |
| 预扫描后台线程 | threading.Thread(daemon=True) → 统计完后 root.after(0, update_ui) | 不阻塞弹窗显示 | 扫描期间按钮 disabled；扫描完 after 切回 GUI 线程再 enable |
| 默认选中 union | Radiobutton 初始 StringVar = "union" | dev-steps 要求 A∪B 最安全 | 不要留未选中状态（会让用户困惑） |
| 二次确认 | A→B 时用 FolderScanner 对比估算 B 多余文件数 > 100 → messagebox.askyesno | 避免误删 | 只在"开始同步"时检查，不是选中 radio 就检查 |
| 文件数/大小统计 | scan_iter 逐个累加 size（不调 scan 全量到内存） | 大目录不 OOM | 别忘了 is_dir=True 的条目 size=0，不计入总大小 |
| 取消等同于不加 pair | 返回 None | 调用方拿 None 后 manager.remove_pair 回滚 | 本弹窗不管回滚逻辑，只返回 None |

## 4.1 易错点详解

### 易错点 W2-S1：后台扫描 + after 切线程更新 UI

```python
def _start_prescan(self) -> None:
    """启动后台预扫描线程。弹窗打开时立即调用。"""
    self._btn_start.config(state="disabled")
    self._lbl_status.config(text="正在统计文件...")
    self._scan_thread = threading.Thread(
        target=self._prescan_worker, daemon=True,
    )
    self._scan_thread.start()

def _prescan_worker(self) -> None:
    """后台线程：扫描 A 和 B 的文件数+总大小。"""
    log = get_app_logger(__name__)
    try:
        a_count, a_size = self._count_folder(self.folder_a)
        b_count, b_size = self._count_folder(self.folder_b)
        # 切回 GUI 线程更新
        self._window.after(0, self._on_prescan_done, a_count, a_size, b_count, b_size)
    except Exception:
        log.exception("预扫描失败")
        self._window.after(0, self._on_prescan_error)

def _count_folder(self, path: Path) -> tuple[int, int]:
    """统计文件数和总字节数（用 scan_iter 流式）。"""
    scanner = FolderScanner(path, ExcludeFilter([]))
    count = 0
    total_size = 0
    for meta in scanner.scan_iter():
        if not meta.is_dir:
            count += 1
            total_size += meta.size
    return count, total_size

def _on_prescan_done(self, a_count, a_size, b_count, b_size) -> None:
    """GUI 线程回调：更新统计显示，启用按钮。"""
    self._lbl_a_info.config(
        text=f"A: {self.folder_a}  ({a_count} 文件，{self._fmt_size(a_size)})",
    )
    self._lbl_b_info.config(
        text=f"B: {self.folder_b}  ({b_count} 文件，{self._fmt_size(b_size)})",
    )
    self._a_count = a_count
    self._b_count = b_count
    self._lbl_status.config(text="")
    self._btn_start.config(state="normal")

def _on_prescan_error(self) -> None:
    """预扫描失败：显示提示，仍允许操作。"""
    self._lbl_status.config(text="统计失败，仍可选择策略")
    self._btn_start.config(state="normal")

@staticmethod
def _fmt_size(size_bytes: int) -> str:
    """格式化字节为人类可读。"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024*1024):.1f} MB"
    return f"{size_bytes / (1024*1024*1024):.1f} GB"
```

**关键点**：
- 后台线程完成后**必须用 `after(0, callback)` 切回 GUI 线程**（直接改 Label 会 crash）
- 扫描失败不致命：显示"统计失败"但允许继续选策略
- `_count_folder` 用 `scan_iter`（不是 `scan`），避免大目录全量进内存
- daemon=True：窗口取消关闭时线程自动跟着死

### 易错点 W2-S2：模态弹窗返回值

```python
def show(self) -> Optional[str]:
    self._result: Optional[str] = None

    # 创建 Toplevel
    if self._parent is None:
        self._parent = tk.Tk()
        self._parent.withdraw()
        self._owns_parent = True
    else:
        self._owns_parent = False

    self._window = tk.Toplevel(self._parent)
    self._window.title(self.WINDOW_TITLE)
    self._window.geometry(self.WINDOW_SIZE)
    self._window.resizable(False, False)
    self._window.transient(self._parent)
    self._window.grab_set()
    self._window.protocol("WM_DELETE_WINDOW", self._on_cancel)

    self._build_ui()
    self._start_prescan()

    # 阻塞直到窗口关闭
    self._parent.wait_window(self._window)

    # 清理自建 parent
    if self._owns_parent:
        self._parent.destroy()

    return self._result

def _on_confirm(self) -> None:
    """开始同步按钮。"""
    strategy = self._strategy_var.get()

    # 二次确认：A→B 且预扫描显示 B 文件数 > 100
    if strategy == STRATEGY_A_TO_B and getattr(self, "_b_count", 0) > CONFIRM_DELETE_THRESHOLD:
        if not messagebox.askyesno(
            "确认删除",
            f"B 端有 {self._b_count} 个文件将被删除（移入回收站），确定？",
            parent=self._window,
        ):
            return  # 用户取消，不关窗口

    # B→A 同理
    if strategy == STRATEGY_B_TO_A and getattr(self, "_a_count", 0) > CONFIRM_DELETE_THRESHOLD:
        if not messagebox.askyesno(
            "确认删除",
            f"A 端有 {self._a_count} 个文件将被删除（移入回收站），确定？",
            parent=self._window,
        ):
            return

    self._result = strategy
    self._window.destroy()

def _on_cancel(self) -> None:
    self._result = None
    self._window.destroy()
```

**关键点**：
- `self._result` 在 show 开头初始化为 None；确定时赋策略字符串；取消时保持 None
- `wait_window` 阻塞→ 窗口 destroy → show 函数继续 → return self._result
- 二次确认只在策略是"镜像模式"**且**多余文件超阈值时触发
- B→A 也要检查 A 端文件数（对称逻辑，dev-steps 只说了 B→A，但对称更安全）
- `getattr(self, "_b_count", 0)` 防扫描未完成时 _b_count 不存在

### 易错点 W2-S3：Radiobutton + StringVar

```python
def _build_ui(self) -> None:
    # ... Label 部分省略 ...

    # 策略选择
    self._strategy_var = tk.StringVar(value=STRATEGY_UNION)  # 默认 union

    strategies = [
        (STRATEGY_A_TO_B, "A → B    以 A 为准，B 变为 A 的镜像"),
        (STRATEGY_B_TO_A, "B → A    以 B 为准，A 变为 B 的镜像"),
        (STRATEGY_UNION,  "A ∪ B    合集模式，互相补齐（推荐）"),
    ]
    for value, text in strategies:
        ttk.Radiobutton(
            self._frame, text=text,
            variable=self._strategy_var, value=value,
        ).pack(anchor="w", padx=20, pady=4)

    # 按钮
    btn_frame = ttk.Frame(self._frame)
    btn_frame.pack(side="bottom", fill="x", padx=10, pady=10)
    self._btn_start = ttk.Button(
        btn_frame, text="开始同步", command=self._on_confirm, state="disabled",
    )
    self._btn_start.pack(side="right", padx=5)
    ttk.Button(btn_frame, text="取消", command=self._on_cancel).pack(side="right")
```

**关键点**：
- `StringVar(value=STRATEGY_UNION)` 设置默认选中 union
- Radiobutton 的 `variable` 必须是同一个 StringVar 实例
- `_btn_start` 初始 disabled，预扫描完后 enable

### 易错点 G1：_count_folder 异常隔离

```python
def _count_folder(self, path: Path) -> tuple[int, int]:
    """不要让单个坏文件打断统计。"""
    scanner = FolderScanner(path, ExcludeFilter([]))
    count = 0
    total_size = 0
    for meta in scanner.scan_iter():
        if not meta.is_dir:
            count += 1
            total_size += meta.size
    return count, total_size
```

**关键点**：
- `FolderScanner.scan_iter()` 内部已处理权限异常（记 WARNING 跳过）
- 不需要在这里额外 try/except 每个 meta（scanner 已做）
- 但**外层** `_prescan_worker` 必须 try/except 包住整体（万一 path 不存在 → FileNotFoundError）

## 5. 验收标准

- [ ] `InitialSyncDialog` 追加在 `src/gui/dialogs.py`（与 FolderPairDialog 同文件）
- [ ] 常量 `STRATEGY_A_TO_B`、`STRATEGY_B_TO_A`、`STRATEGY_UNION`、`CONFIRM_DELETE_THRESHOLD` 定义
- [ ] `show()` 返回类型 `Optional[str]`，有 docstring
- [ ] 弹窗是模态（grab_set + wait_window）
- [ ] 默认选中 union
- [ ] 显示 A 和 B 的文件数 + 总大小（预扫描完成后）
- [ ] 预扫描期间"开始同步"按钮 disabled + 显示"正在统计文件..."
- [ ] 预扫描失败时仍可操作（按钮 enable，显示"统计失败"）
- [ ] 选 A→B + B 文件数 > 100 → 弹二次确认
- [ ] 选 B→A + A 文件数 > 100 → 弹二次确认
- [ ] 二次确认选"否"→ 不关窗口
- [ ] "开始同步"返回对应策略字符串
- [ ] "取消"/× 返回 None
- [ ] parent=None 时创建隐藏 Tk 且 show 返回后 destroy
- [ ] 后台扫描用 daemon 线程 + `after(0, ...)` 切回 GUI 线程
- [ ] `_fmt_size` 格式化正确（B/KB/MB/GB 各区间）
- [ ] dialogs.py 整体 ≤ 300 行（如超：拆出 `initial_sync_dialog.py`）
- [ ] 方法 ≤ 50 行
- [ ] 无裸 print，无吞异常
- [ ] `pytest tests/unit/test_initial_sync_dialog.py -v` 全绿

## 6. 测试要点

### 单元测试（mock tkinter + mock FolderScanner）

- show() 模拟"确定"（mock destroy 触发 wait_window 返回）→ 返回策略字符串
- show() 模拟"取消"→ 返回 None
- _fmt_size(0) → "0 B"
- _fmt_size(1023) → "1023 B"
- _fmt_size(1024) → "1.0 KB"
- _fmt_size(1048576) → "1.0 MB"
- _fmt_size(1073741824) → "1.0 GB"
- _on_confirm 策略=union → self._result == "union"
- _on_confirm 策略=a_to_b + _b_count=50 → 不弹二次确认
- _on_confirm 策略=a_to_b + _b_count=200 + askyesno 返回 True → confirm
- _on_confirm 策略=a_to_b + _b_count=200 + askyesno 返回 False → 不 destroy
- _prescan_worker 正常 → after 被调用 + _on_prescan_done 参数正确
- _prescan_worker scanner 抛异常 → _on_prescan_error 被调用
- parent=None → 不抛异常

### 手动测试 `tests/manual/initial_sync_smoke.py`

准备两个临时目录（A 含 10 文件、B 含 5 文件），构造弹窗手动操作。

### 注意

- mock FolderScanner.scan_iter 返回假的 FileMetadata 列表控制统计结果
- mock tkinter 同 3.5 测试模式
- dialogs.py 两个弹窗合计行数控制：如 > 300 行则 `InitialSyncDialog` 拆到 `src/gui/initial_sync_dialog.py`

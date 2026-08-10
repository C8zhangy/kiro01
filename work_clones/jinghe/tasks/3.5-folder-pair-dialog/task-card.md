# 任务卡：3.5 文件夹对管理弹窗

> 规划者：planner-window
> 创建时间：2026-05-19 11:14:00
> 任务卡版本：3.5-v1
> 对应开发步骤：docs/dev-steps/03-stage3-gui.md 步骤 3.5
> 执行者：GPT-5.5（详尽风格）

## 1. 任务范围

做：实现 `src/gui/dialogs.py`（part 1）的 `FolderPairDialog` 类（tkinter 模态弹窗，管理同步文件夹对）；编写单元测试 `tests/unit/test_folder_pair_dialog.py`（mock tkinter） + 手动测试 `tests/manual/folder_pair_smoke.py`。
不做：不实现首次同步策略弹窗（步骤 3.6）；不实现冲突弹窗（3.7）；不修改 manager；弹窗内不启动首次同步（3.6 做）；不做美化（用默认 ttk 主题）。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.9 | `SyncManager.add_pair(folder_a: Path, folder_b: Path) -> str`、`remove_pair(pair_id: str)`、`get_pairs() -> list[SyncPair]`；`SyncPair(id, folder_a, folder_b, enabled, initial_sync_done)` |
| 1.4 | `get_app_logger(name)` |

无新依赖。tkinter + ttk 是 Python 标准库。

**重要约束**：
- `FolderPairDialog` 接收 `manager: SyncManager`（真实实例或 mock）
- 弹窗内只做 UI 交互 + 校验；点"确定"时批量调用 manager 操作
- 模态弹窗：打开后用户不能操作主窗口，直到关闭

## 3. 接口契约

```python
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from typing import Optional

from src.manager import SyncManager, SyncPair
from src.logger import get_app_logger


class FolderPairDialog:
    """文件夹对管理模态弹窗。

    用法：
        dialog = FolderPairDialog(manager, parent=root_or_none)
        dialog.show()  # 阻塞直到用户关闭
    """

    WINDOW_TITLE: str = "管理同步文件夹对"
    WINDOW_SIZE: str = "500x350"

    def __init__(
        self,
        manager: SyncManager,
        parent: Optional[tk.Tk] = None,
    ) -> None:
        """
        Args:
            manager: SyncManager 实例（用于读取/修改 pair）
            parent: 父窗口（模态绑定用）；None 时创建隐藏的临时 Tk
        """

    def show(self) -> None:
        """弹出模态弹窗，阻塞直到用户关闭（确定/取消/×）。

        内部流程：
        1. 读取 manager.get_pairs() 初始化列表
        2. 用户交互（增删改）
        3. 用户点"确定"→ 批量应用变更到 manager
        4. 用户点"取消"/×→ 不修改 manager
        """

    @staticmethod
    def validate_pair(folder_a: Path, folder_b: Path) -> Optional[str]:
        """校验文件夹对合法性。

        检查：
        1. A 和 B 不是同一目录
        2. A 不是 B 的子目录
        3. B 不是 A 的子目录
        4. A 和 B 都是已存在的目录

        Args: folder_a, folder_b: 绝对路径
        Returns: None 表示通过；非 None 为错误信息字符串
        """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 模态实现 | `grab_set()` + `wait_window()` | 标准 tkinter 模态模式 | 必须 `grab_set` + `wait_window` 配合；只用 `grab_set` 不阻塞 |
| 列表控件 | `ttk.Treeview(columns=["enabled","folder_a","folder_b"])` | 可多列显示 + 勾选框模拟 | Treeview 没有原生复选框，用 tag "☑"/"☐" 模拟 |
| 路径包含判断 | `Path.resolve()` → 尝试 `a.relative_to(b)` 和 `b.relative_to(a)` | 标准库能力 | `relative_to` 不成功抛 ValueError，**要用 try/except 判断** |
| 变更暂存 | 内部维护 `_pending_add / _pending_remove / _pending_edit` 三个列表 | 确定时一次性 apply | 不在交互时直接调 manager（否则取消无法回滚） |
| parent 为 None 时处理 | 创建隐藏 Tk 实例 | 手动测试脚本可能无 root | 记得 `parent.withdraw()`；弹窗关闭后 `parent.destroy()` |
| 删除确认 | `messagebox.askyesno` | dev-steps 要求 | 不要默认 yes（误删风险） |
| 路径选择 | `filedialog.askdirectory(initialdir=...)` | 标准做法 | 返回空串表示用户取消，不是 None |

## 4.1 易错点详解

### 易错点 W2-M1：模态弹窗完整模式（grab_set + wait_window）

```python
def show(self) -> None:
    # 创建弹窗 Toplevel
    self._window = tk.Toplevel(self._parent)
    self._window.title(self.WINDOW_TITLE)
    self._window.geometry(self.WINDOW_SIZE)
    self._window.resizable(False, False)

    # 模态设置
    self._window.transient(self._parent)  # 关联父窗口
    self._window.grab_set()               # 拦截所有输入到本窗口

    # 绑定关闭事件（点 × 按钮）
    self._window.protocol("WM_DELETE_WINDOW", self._on_cancel)

    # 构建 UI
    self._build_ui()

    # 阻塞直到窗口销毁
    self._parent.wait_window(self._window)  # ← 关键！必须调这个才能阻塞 show()
```

**关键点**：
- `grab_set()` 让鼠标/键盘事件只到本窗口——但 **不阻塞调用线程**
- `wait_window()` 才是阻塞，直到 `self._window.destroy()` 被调用
- 不调 `wait_window()` → `show()` 立即返回，调用方以为用户已操作完
- `protocol("WM_DELETE_WINDOW", ...)` 防止 × 按钮直接 destroy 绕过清理

### 易错点 G4-P1：路径包含关系判断

```python
@staticmethod
def validate_pair(folder_a: Path, folder_b: Path) -> Optional[str]:
    """路径校验。

    Returns: None=通过；str=错误原因
    """
    a = folder_a.resolve()
    b = folder_b.resolve()

    # 1. 同一目录
    if a == b:
        return "A 和 B 不能是同一文件夹"

    # 2. A 是 B 的子目录（B 包含 A）
    try:
        a.relative_to(b)
        return "A 不能是 B 的子目录"
    except ValueError:
        pass

    # 3. B 是 A 的子目录（A 包含 B）
    try:
        b.relative_to(a)
        return "B 不能是 A 的子目录"
    except ValueError:
        pass

    # 4. 目录存在性
    if not a.is_dir():
        return f"A 路径不存在或不是目录：{a}"
    if not b.is_dir():
        return f"B 路径不存在或不是目录：{b}"

    return None
```

**关键点**：
- **必须 `resolve()`** 把 `..`、符号链接、大小写统一
- `relative_to` 成功 = 存在包含关系 → 返回错误；抛 ValueError = 无包含关系
- GPT-5.5 常见错误：用字符串 `startswith` 判断包含（`C:\Work` 和 `C:\Workshop` 误判）

### 易错点 W2-M2：Treeview 复选框模拟

tkinter Treeview 没有原生复选框。用文本 "☑"/"☐" 模拟：

```python
def _build_tree(self) -> None:
    columns = ("enabled", "folder_a", "arrow", "folder_b")
    self._tree = ttk.Treeview(
        self._frame, columns=columns, show="headings", height=8,
    )
    self._tree.heading("enabled", text="启用")
    self._tree.heading("folder_a", text="文件夹 A")
    self._tree.heading("arrow", text="")
    self._tree.heading("folder_b", text="文件夹 B")

    self._tree.column("enabled", width=40, anchor="center")
    self._tree.column("folder_a", width=180)
    self._tree.column("arrow", width=30, anchor="center")
    self._tree.column("folder_b", width=180)

    # 填充数据
    for pair in self._pairs:
        check = "☑" if pair.enabled else "☐"
        self._tree.insert("", "end", iid=pair.id, values=(
            check, str(pair.folder_a), "↔", str(pair.folder_b),
        ))

    # 双击切换复选框
    self._tree.bind("<Double-1>", self._on_tree_double_click)

def _on_tree_double_click(self, event) -> None:
    """双击第一列切换 enabled。"""
    item_id = self._tree.focus()
    if not item_id:
        return
    col = self._tree.identify_column(event.x)
    if col == "#1":  # enabled 列
        # 翻转
        pair = self._find_pair(item_id)
        if pair:
            pair.enabled = not pair.enabled
            check = "☑" if pair.enabled else "☐"
            self._tree.set(item_id, "enabled", check)
```

**关键点**：
- `identify_column` 返回 `#1`、`#2` 等字符串（从 1 开始，不是 0）
- 只处理第一列的双击（enabled 列），其他列不响应
- `_pairs` 是内部副本（不是 manager.get_pairs() 原始引用），修改不影响 manager 直到确定

### 易错点 W2-M3：确定时批量 apply + 错误处理

```python
def _on_confirm(self) -> None:
    """确定按钮回调：把变更一次性应用到 manager。"""
    log = get_app_logger(__name__)

    # 1. 先删除
    for pair_id in self._pending_remove:
        try:
            self.manager.remove_pair(pair_id)
            log.info("已删除 pair: %s", pair_id)
        except Exception:
            log.exception("删除 pair %s 失败", pair_id)

    # 2. 再新增
    for a, b in self._pending_add:
        try:
            new_id = self.manager.add_pair(a, b)
            log.info("已新增 pair: %s (%s ↔ %s)", new_id, a, b)
        except ValueError as e:
            messagebox.showerror("新增失败", str(e), parent=self._window)
            return  # 不关窗口，让用户修正
        except Exception:
            log.exception("新增 pair 失败 (%s ↔ %s)", a, b)

    # 3. 关闭弹窗
    self._window.destroy()

def _on_cancel(self) -> None:
    """取消/× 回调：放弃所有变更。"""
    self._pending_add.clear()
    self._pending_remove.clear()
    self._window.destroy()
```

**关键点**：
- `_on_confirm` 内 add_pair 抛 ValueError（目录不存在）时 **不关窗口**，显示错误，让用户修正
- 其他异常只记日志，不弹框（避免连环弹窗）
- 先删后加（避免"删了旧的、加新的同 ID"冲突）
- `_window.destroy()` 触发 `wait_window` 返回

### 易错点 G4-P2：filedialog.askdirectory 返回空串（不是 None）

```python
def _on_add(self) -> None:
    """新增按钮回调。"""
    folder_a = filedialog.askdirectory(
        title="选择文件夹 A", parent=self._window,
    )
    if not folder_a:  # ← 用户取消时返回 ""（空串），不是 None
        return

    folder_b = filedialog.askdirectory(
        title="选择文件夹 B", parent=self._window,
    )
    if not folder_b:
        return

    a_path = Path(folder_a).resolve()
    b_path = Path(folder_b).resolve()

    # 校验
    err = self.validate_pair(a_path, b_path)
    if err:
        messagebox.showerror("校验失败", err, parent=self._window)
        return

    # 暂存（不立即 add_pair）
    self._pending_add.append((a_path, b_path))
    # UI 更新
    self._tree.insert("", "end", values=("☑", str(a_path), "↔", str(b_path)))
```

**关键点**：
- `askdirectory` 返回 `""` 而不是 `None`！用 `if not folder_a:` 判断
- `parent=self._window` 让文件选择弹窗绑定到当前对话框
- `resolve()` 统一路径形式
- 新增后立即更新 Treeview（但 manager 不变，直到确定）

## 5. 验收标准

- [ ] `src/gui/dialogs.py` 存在，含 `FolderPairDialog` 类（3 个公共方法：`__init__`、`show`、`validate_pair`）
- [ ] `validate_pair` 是静态方法，类型注解完整
- [ ] 所有公共方法有 docstring
- [ ] 弹窗是模态（grab_set + wait_window）
- [ ] 弹窗标题 "管理同步文件夹对"
- [ ] 弹窗显示当前所有 pair（从 manager.get_pairs 读取）
- [ ] 每行显示：启用复选框 + 文件夹 A + ↔ + 文件夹 B
- [ ] "新增"流程：选 A → 选 B → 校验通过 → 列表新增一行
- [ ] 用户取消选择（askdirectory 空串）→ 不新增
- [ ] "编辑"流程：选中一行 → 弹出选择器预填路径（或清空重选）→ 校验 → 更新行
- [ ] "删除"流程：选中一行 → `askyesno` 确认 → 列表移除
- [ ] 双击 enabled 列切换 ☑/☐
- [ ] validate_pair：同一目录 → 返回错误
- [ ] validate_pair：A 是 B 子目录 → 返回错误
- [ ] validate_pair：B 是 A 子目录 → 返回错误
- [ ] validate_pair：目录不存在 → 返回错误
- [ ] validate_pair：合法 pair → 返回 None
- [ ] 确定按钮：变更应用到 manager（remove + add）
- [ ] 确定按钮：add_pair 抛 ValueError 时弹 messagebox 不关窗口
- [ ] 取消/× 按钮：不修改 manager
- [ ] parent=None 时创建隐藏 Tk 不报错
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行
- [ ] 无裸 print，无吞异常
- [ ] `pytest tests/unit/test_folder_pair_dialog.py -v` 全绿

## 6. 测试要点

### 单元测试（mock tkinter + mock manager）

- validate_pair(同一目录) → 非 None 错误信息
- validate_pair(A 是 B 子目录) → 错误
- validate_pair(B 是 A 子目录) → 错误
- validate_pair(目录不存在) → 错误
- validate_pair(正常合法 pair) → None
- validate_pair 用 resolve 统一路径（如大小写不一致的同路径）
- validate_pair 不被 "C:\Work" vs "C:\Workshop" 误判（字符串包含陷阱）
- FolderPairDialog 构造：manager.get_pairs() 被调一次
- _on_cancel 后 manager.add_pair / remove_pair **未被调用**
- _on_confirm 后 manager.remove_pair 对 pending_remove 的每项被调用
- _on_confirm 后 manager.add_pair 对 pending_add 的每项被调用
- askdirectory 返回 "" → 不新增

### 手动测试 `tests/manual/folder_pair_smoke.py`

```python
# 用 FakeManager + FakePairs 构造，测试弹窗交互：
# 1. 打开弹窗看到初始 pair 列表
# 2. 新增一对 → 列表新增
# 3. 删除一对 → 确认后列表消失
# 4. 双击 enabled → 切换 ☑/☐
# 5. 确定后打印 manager 被调用的记录
# 6. 取消后打印"无变更"
```

### 注意

- 单元测试 mock `tk.Toplevel`、`ttk.Treeview`、`filedialog.askdirectory`、`messagebox.askyesno`、`messagebox.showerror`
- validate_pair 是纯逻辑（用 tmp_path 创建真实目录测试）——这部分**不需要 mock tkinter**
- 手动测试需要真实桌面环境

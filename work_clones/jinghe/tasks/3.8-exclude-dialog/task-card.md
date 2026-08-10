# 任务卡：3.8 排除规则编辑弹窗

> 规划者：planner-window
> 创建时间：2026-05-19 20:39:01
> 任务卡版本：3.8-v1
> 对应开发步骤：docs/dev-steps/03-stage3-gui.md 步骤 3.8
> 执行者：GPT-5.5（详尽风格）

## 1. 任务范围

做：在 `src/gui/dialogs.py`（或因行数拆到 `src/gui/exclude_dialog.py`）追加 `ExcludeRulesDialog` 类；编写单元测试 `tests/unit/test_exclude_dialog.py` + 手动测试 `tests/manual/exclude_dialog_smoke.py`。
不做：不修改 ExcludeFilter（2.1）；不修改 Config（1.3）；不修改 watcher；不做 glob 语法高亮。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 1.3 | `Config.get("exclude.patterns") -> list[str]`；`Config.set("exclude.patterns", list[str])` |
| 2.1 | `ExcludeFilter.update_patterns(patterns: list[str])` |
| 2.9 | `SyncManager` 内持有的各 watcher 的 ExcludeFilter 引用 → 更新路径：`config.set → config.on_change callback → manager 内 filter.update_patterns`（已在 2.9 实现 on_change 绑定） |
| 1.4 | `get_app_logger(name)` |

无新依赖。

**重要约束**：
- 弹窗内只编辑列表 + 调 `config.set("exclude.patterns", new_list)`
- watcher 生效是通过 Config 的 on_change callback 自动传播（不由弹窗直接调 watcher）
- `*.镜合tmp` 规则强制保留，UI 上不允许删除

## 3. 接口契约

```python
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from typing import Optional

from src.config import Config
from src.logger import get_app_logger


# 强制保留的规则（不允许用户删除）
PROTECTED_PATTERNS: list[str] = ["*.镜合tmp"]

# 默认规则集（恢复默认时使用）
DEFAULT_PATTERNS: list[str] = [
    "*.tmp",
    "*.swp",
    "~$*",
    "Thumbs.db",
    ".DS_Store",
    "desktop.ini",
    "*.镜合tmp",
]


class ExcludeRulesDialog:
    """排除规则编辑弹窗（模态）。

    用法：
        dialog = ExcludeRulesDialog(config, parent=root_or_none)
        dialog.show()  # 阻塞；确定后规则自动写入 config
    """

    WINDOW_TITLE: str = "排除规则"
    WINDOW_SIZE: str = "400x380"

    def __init__(
        self,
        config: Config,
        parent: Optional[tk.Tk] = None,
    ) -> None:
        """
        Args:
            config: 已 load 的 Config 实例
            parent: 父窗口；None 时创建隐藏 Tk
        """

    def show(self) -> None:
        """弹出模态弹窗，阻塞直到用户关闭。

        确定：规则写入 config（config.set 触发 on_change 传播到 watcher）
        取消/×：不修改 config
        """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 模态弹窗 | grab_set + wait_window（同 3.5/3.6） | 标准 tkinter 模态 | 必须 wait_window 阻塞 |
| 列表控件 | tk.Listbox（selectmode=SINGLE） | 简单列表编辑，无需多列 | 选中项用 curselection() 获取索引 |
| 添加规则 | simpledialog.askstring | 一行输入够用 | askstring 取消返回 None（不是空串） |
| 删除保护 | 删除时检查 PROTECTED_PATTERNS | `*.镜合tmp` 不能删 | 尝试删除时弹 messagebox 提示 |
| 重复检查 | 添加前 `if pattern in current_list` | 避免重复 | 不区分大小写检查（Windows 文件不区分） |
| 恢复默认 | messagebox.askyesno 确认后替换整个列表 | 防误操作 | 不要追加，是整体替换 |
| 确定时写入 | `config.set("exclude.patterns", list)` | Config.set 自动 save + 通知 | 不要自己调 config.save |
| 规则合法性校验 | 不包含 `\x00`，长度 > 0，不全空白 | 基本防御 | 不做 glob 语法完整校验（fnmatch 什么都能吃） |
| parent=None 处理 | 同 3.5/3.6 模式 | 一致性 | 创建隐藏 Tk + owns_parent |

## 4.1 易错点详解

### 易错点 W2-E1：Listbox 增删操作

```python
def _build_ui(self) -> None:
    f = ttk.Frame(self._window, padding=10)
    f.pack(fill="both", expand=True)

    ttk.Label(f, text="当前规则（glob 模式）：").pack(anchor="w")

    # Listbox + Scrollbar
    list_frame = ttk.Frame(f)
    list_frame.pack(fill="both", expand=True, pady=5)
    scrollbar = ttk.Scrollbar(list_frame)
    scrollbar.pack(side="right", fill="y")
    self._listbox = tk.Listbox(
        list_frame, selectmode=tk.SINGLE,
        yscrollcommand=scrollbar.set, height=10,
    )
    self._listbox.pack(side="left", fill="both", expand=True)
    scrollbar.config(command=self._listbox.yview)

    # 填充数据
    for pattern in self._patterns:
        self._listbox.insert(tk.END, pattern)

    # 按钮
    btn_frame = ttk.Frame(f)
    btn_frame.pack(fill="x", pady=5)
    ttk.Button(btn_frame, text="+ 添加", command=self._on_add).pack(side="left", padx=3)
    ttk.Button(btn_frame, text="- 删除", command=self._on_delete).pack(side="left", padx=3)
    ttk.Button(btn_frame, text="↺ 恢复默认", command=self._on_reset).pack(side="left", padx=3)

    # 提示
    ttk.Label(f, text="提示：以 / 结尾匹配目录，如 node_modules/", foreground="gray").pack(anchor="w", pady=3)

    # 确定/取消
    action_frame = ttk.Frame(f)
    action_frame.pack(fill="x")
    ttk.Button(action_frame, text="确定", command=self._on_confirm).pack(side="right", padx=5)
    ttk.Button(action_frame, text="取消", command=self._on_cancel).pack(side="right")
```

**关键点**：
- Listbox 的 `selectmode=tk.SINGLE`（单选）
- 滚动条绑定：Scrollbar → `command=listbox.yview`；Listbox → `yscrollcommand=scrollbar.set`
- 填充数据从 `self._patterns`（初始化时从 config 拷贝来的 list）

### 易错点 W2-E2：添加 / 删除逻辑

```python
def _on_add(self) -> None:
    pattern = simpledialog.askstring(
        "添加排除规则", "输入 glob 模式（如 *.log、node_modules/）：",
        parent=self._window,
    )
    if pattern is None:  # ← 取消返回 None，不是空串！
        return
    pattern = pattern.strip()
    if not pattern:
        messagebox.showwarning("无效", "规则不能为空", parent=self._window)
        return
    if pattern.lower() in [p.lower() for p in self._patterns]:
        messagebox.showwarning("重复", f"规则 '{pattern}' 已存在", parent=self._window)
        return
    self._patterns.append(pattern)
    self._listbox.insert(tk.END, pattern)

def _on_delete(self) -> None:
    sel = self._listbox.curselection()
    if not sel:
        return  # 无选中项，静默
    idx = sel[0]
    pattern = self._patterns[idx]

    # 保护检查
    if pattern in PROTECTED_PATTERNS:
        messagebox.showwarning(
            "不可删除",
            f"规则 '{pattern}' 是系统保护项，不能删除",
            parent=self._window,
        )
        return

    self._patterns.pop(idx)
    self._listbox.delete(idx)

def _on_reset(self) -> None:
    if not messagebox.askyesno(
        "恢复默认", "确定恢复为默认规则？当前自定义规则将丢失。",
        parent=self._window,
    ):
        return
    self._patterns = list(DEFAULT_PATTERNS)  # 深拷贝
    self._listbox.delete(0, tk.END)
    for p in self._patterns:
        self._listbox.insert(tk.END, p)
```

**关键点**：
- `askstring` 取消返回 **None**（不是 ""）；空串需要额外 strip+判空
- 重复检查用 `.lower()` 比对（Windows 不区分大小写）
- 删除保护：`PROTECTED_PATTERNS` 中的规则弹窗提示不让删
- 恢复默认：**整体替换**，不是追加；`list(DEFAULT_PATTERNS)` 深拷贝

### 易错点 W2-E3：确定时写 config 即可（不直接调 watcher）

```python
def _on_confirm(self) -> None:
    # 确保 PROTECTED_PATTERNS 都在（防用户清空后添加了其他没加保护项）
    for protected in PROTECTED_PATTERNS:
        if protected not in self._patterns:
            self._patterns.append(protected)

    # 写入 config → config.set 自动 save + 触发 on_change → watcher 更新
    self.config.set("exclude.patterns", self._patterns)
    get_app_logger(__name__).info("排除规则已更新：%d 条", len(self._patterns))
    self._window.destroy()

def _on_cancel(self) -> None:
    self._window.destroy()
```

**关键点**：
- 确定时最后一道保障：确保 PROTECTED 都在（防 bug）
- **只调 `config.set`**——不要直接调 `filter.update_patterns`（那是 config 的 on_change 回调负责的）
- 不调 `config.save()`——`config.set` 内部自动 save

## 5. 验收标准

- [ ] `ExcludeRulesDialog` 类存在（dialogs.py 或独立文件）
- [ ] 常量 `PROTECTED_PATTERNS` 和 `DEFAULT_PATTERNS` 定义
- [ ] `show()` 是模态（grab_set + wait_window）
- [ ] 弹窗显示当前 config 中的所有排除规则
- [ ] "添加"：输入非空规则 → 列表新增
- [ ] "添加"：输入空/None → 不添加 + 提示
- [ ] "添加"：输入已存在规则 → 不添加 + 提示"已存在"
- [ ] "删除"：选中普通规则 → 列表移除
- [ ] "删除"：选中 *.镜合tmp → 弹窗"不可删除"
- [ ] "删除"：无选中 → 静默
- [ ] "恢复默认"：弹确认 → 列表替换为 DEFAULT_PATTERNS
- [ ] "恢复默认"：取消 → 不变
- [ ] "确定"：调 config.set("exclude.patterns", ...) 且列表含 PROTECTED
- [ ] "取消"/×：不修改 config
- [ ] parent=None 不报错
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行
- [ ] 无裸 print，无吞异常
- [ ] `pytest tests/unit/test_exclude_dialog.py -v` 全绿

## 6. 测试要点

### 单元测试（mock tkinter + mock config）

- 构造：config.get("exclude.patterns") 返回 ["*.tmp","*.镜合tmp"] → _patterns 初始化含这 2 项
- _on_add(askstring 返回 "*.log") → _patterns 含 "*.log"
- _on_add(askstring 返回 None) → _patterns 不变
- _on_add(askstring 返回 "") → _patterns 不变
- _on_add(askstring 返回 "*.TMP") → 提示重复（不区分大小写）
- _on_delete(选中 "*.tmp") → _patterns 不含 "*.tmp"
- _on_delete(选中 "*.镜合tmp") → _patterns 仍含（弹 messagebox）
- _on_delete(无选中) → _patterns 不变
- _on_reset(askyesno=True) → _patterns == DEFAULT_PATTERNS
- _on_reset(askyesno=False) → _patterns 不变
- _on_confirm → config.set 被调用一次，参数含 "*.镜合tmp"
- _on_cancel → config.set **未被调用**

### 手动测试 `tests/manual/exclude_dialog_smoke.py`

用 FakeConfig 构造弹窗：添加/删除/恢复默认/确定取消各操作一遍。

### 注意

- mock 列表：`tk.Toplevel`、`tk.Listbox`、`simpledialog.askstring`、`messagebox.*`
- DEFAULT_PATTERNS 必须含 `*.镜合tmp`（验收强制项）
- 这是阶段三最后一步，PASS 后阶段三完工

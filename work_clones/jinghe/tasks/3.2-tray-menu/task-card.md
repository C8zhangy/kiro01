# 任务卡：3.2 托盘右键菜单与状态切换

> 规划者：planner-window
> 创建时间：2026-05-19 09:54:38
> 任务卡版本：3.2-v1
> 对应开发步骤：docs/dev-steps/03-stage3-gui.md 步骤 3.2
> 执行者：GPT-5.5（详尽风格）

## 1. 任务范围

做：在 `src/gui/tray.py` 追加 `MenuItem` 数据类 + `TrayMenu` 类 + `TrayIcon.set_menu()`；编写手动测试 `tests/manual/menu_smoke.py` + 单元测试 `tests/unit/test_tray_menu.py`。
不做：不实现具体菜单业务逻辑（"开机自启"等具体功能在阶段四）；不做菜单图标（仅文本+勾选）；不集成到 main；不依赖 Config / SyncManager（菜单只调外部传入的 callback）。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 3.1 | `TrayIcon` 已含 `hwnd`、`_safe_call`、`on_right_click` 钩子；本步骤 `set_menu()` 调用后，TrayIcon 内部右键消息触发 `TrayMenu.show(hwnd, x, y)` 而非外部 callback |

依赖已安装：pywin32（步骤 2.5）。

## 3. 接口契约

```python
from __future__ import annotations
import os
import itertools
import subprocess
from dataclasses import dataclass, field
from typing import Callable, Optional

import win32gui
import win32con
import win32api


@dataclass
class MenuItem:
    """菜单项。

    互斥规则：separator=True 时其他字段忽略；submenu 非空时 callback 忽略。

    Attributes:
        label: 菜单文本（中文必须 utf-8 字符串）
        callback: 点击回调；submenu 或 separator 时为 None
        enabled: False 时显示为灰色不可点
        checked: True 时菜单项前显示 ✓
        radio: True 时表示单选项；checked 用于显示选中态
        submenu: 子菜单项列表；非 None 时本项展开为子菜单
        separator: True 时本项为分隔线，其他字段全部忽略
    """
    label: str = ""
    callback: Optional[Callable[[], None]] = None
    enabled: bool = True
    checked: bool = False
    radio: bool = False
    submenu: Optional[list["MenuItem"]] = None
    separator: bool = False


class TrayMenu:
    """托盘右键菜单。

    使用方式：构造（传入 items）→ TrayIcon.set_menu(menu)。
    每次右键弹出时，菜单根据当前 items 状态动态渲染。
    """

    # 菜单 ID 起始值（避免与 Win32 系统命令冲突）
    MENU_ID_BASE: int = 1000

    def __init__(self, items: list[MenuItem]) -> None:
        """
        Args: items: 顶层菜单项列表
        Raises: ValueError: items 为空
        """

    def show(self, hwnd: int, x: int, y: int) -> None:
        """在屏幕坐标 (x, y) 弹出菜单。

        阻塞调用：用户选中或关闭菜单后才返回。
        点击的菜单项的 callback 在本调用栈内同步触发（被 _safe_call 包裹）。

        Args:
            hwnd: 父窗口句柄（接收命令消息）
            x: 屏幕 X 坐标
            y: 屏幕 Y 坐标
        Raises:
            OSError: Win32 API 失败
        """

    def update_item(self, label: str, **fields) -> None:
        """按 label 找到顶层或子菜单中的菜单项，更新其字段。

        若同一 label 存在多个，仅更新第一个匹配项。
        下次 show() 时反映新状态（菜单是动态构建的）。

        Args:
            label: 菜单项的 label 文本（必须精确匹配）
            **fields: 要更新的字段（如 checked=True、enabled=False、label="新文本"）
        Raises:
            KeyError: label 未找到
            ValueError: 试图更新不存在的字段名
        """


# TrayIcon 扩展（在已有类中追加方法）

class TrayIcon:
    # 已有方法保持不变；新增：

    def set_menu(self, menu: Optional["TrayMenu"]) -> None:
        """绑定右键菜单。

        绑定后：右键单击托盘图标自动弹出菜单（在 _wnd_proc 内 GetCursorPos 后调用 menu.show）。
        传入 None 则解除绑定，恢复 on_right_click 原始回调行为。

        Args:
            menu: TrayMenu 实例或 None
        """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 菜单动态构建 | 每次 show 重建 hmenu | dev-steps 明确："不需要在内存里维护状态对象" | 不要缓存 hmenu；每次 show 完调 DestroyMenu 释放 |
| 菜单 ID 分配 | 自增计数器 + MENU_ID_BASE | 避免与 Win32 系统命令冲突（系统命令 ID < 0xF000） | 每次 show 重置 id 计数和 items_by_id 映射；不要全局递增 |
| TrackPopupMenu 必须在 hwnd 前置 | show 内先调 SetForegroundWindow(hwnd) | 否则菜单弹出立即失焦不响应 | 不调用 SetForegroundWindow → 菜单显示但点击无反应 |
| 菜单关闭后必须发 WM_NULL | show 内 TrackPopupMenu 后 PostMessage(hwnd, WM_NULL, 0, 0) | Win32 已知陷阱：不发会留下"幽灵菜单"状态 | 不发 → 第二次右键菜单异常 |
| 中文菜单文本 | pywin32 `AppendMenu` 接受 utf-8 str；测试时确认显示正常 | pywin32 现代版本支持 | 万一显示乱码：换 `AppendMenuW`（pywin32 中是 `AppendMenu`） |
| TrackPopupMenu 返回 cmd | 用 `TPM_RETURNCMD` 标志，返回菜单项 ID 而非发消息 | 简化处理：不需要再处理 WM_COMMAND | 不加 TPM_RETURNCMD 则 cmd 总是 0，回调永远不触发 |
| 子菜单嵌套 | 最多 2 级（dev-steps 已规定） | 用户体验 | 子菜单的 hmenu 也要 DestroyMenu 释放 |
| 菜单回调异常隔离 | 用 TrayIcon 已有的 `_safe_call`（3.1 易错点 D） | 复用同一异常隔离机制 | 不用 _safe_call 直接调 callback，回调挂会让消息循环挂 |
| TrayIcon.set_menu 拦截右键 | TrayIcon 内 _wnd_proc 收到 WM_RBUTTONUP 时优先弹菜单（如果 set_menu 已设），否则调 on_right_click | 兼容已有 on_right_click 接口 | set_menu 必须保存到 self._menu；判断 None 时 fallback |
| 弹出位置 | _wnd_proc 收到 WM_RBUTTONUP 时调 `win32gui.GetCursorPos()` 取屏幕坐标传给 menu.show | 鼠标位置最准确 | 不要用 lparam 解码（lparam 在托盘消息里不是坐标） |

## 4.1 易错点详解

### 易错点 G1：异常隔离

菜单回调由用户传入，可能 raise。必须用 `_safe_call`（3.1 已实现）包裹：

```python
# show() 内取得 cmd 后
if cmd > 0:
    item = self._items_by_id.get(cmd)
    if item is not None and item.callback is not None:
        # 用 TrayIcon 的 _safe_call；TrayMenu 也实现自己的 _safe_call 副本
        self._safe_call(item.callback)

def _safe_call(self, callback):
    """与 TrayIcon._safe_call 相同模式：吞异常 + 记 traceback。"""
    try:
        callback()
    except Exception:
        get_app_logger(__name__).exception("菜单回调异常")
```

**关键点**：菜单 callback 异常**不能**让 show() 抛出，否则下次右键菜单也起不来。

### 易错点 G3：hmenu 资源清理（必须 DestroyMenu，含子菜单）

```python
def show(self, hwnd: int, x: int, y: int) -> None:
    # 重置 id 池
    self._id_counter = itertools.count(self.MENU_ID_BASE)
    self._items_by_id: dict[int, MenuItem] = {}
    self._submenu_handles: list[int] = []  # 跟踪子菜单 hmenu

    hmenu = win32gui.CreatePopupMenu()
    try:
        self._build_menu(hmenu, self.items)
        win32gui.SetForegroundWindow(hwnd)
        cmd = win32gui.TrackPopupMenu(
            hmenu,
            win32con.TPM_RIGHTBUTTON | win32con.TPM_RETURNCMD,
            x, y, 0, hwnd, None,
        )
        # 必须发 WM_NULL 让菜单状态清理
        win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)

        if cmd > 0:
            item = self._items_by_id.get(cmd)
            if item and item.callback:
                self._safe_call(item.callback)
    finally:
        # 销毁所有子菜单 hmenu
        for sub_hmenu in self._submenu_handles:
            try:
                win32gui.DestroyMenu(sub_hmenu)
            except Exception:
                pass
        # 销毁顶层菜单
        try:
            win32gui.DestroyMenu(hmenu)
        except Exception:
            pass
```

**关键点**：
- 子菜单 hmenu 也是独立的 Win32 资源，必须 DestroyMenu
- 用 try/finally：即使 TrackPopupMenu 抛异常也要清理
- 子菜单 hmenu 在 `_build_menu` 内创建时立即追加到 `_submenu_handles`

### 易错点 W1：Win32 菜单 API 调用顺序

**正确顺序**（一个都不能错）：

```python
def _build_menu(self, hmenu: int, items: list[MenuItem]) -> None:
    for item in items:
        if item.separator:
            win32gui.AppendMenu(hmenu, win32con.MF_SEPARATOR, 0, "")
            continue

        if item.submenu is not None:
            sub_hmenu = win32gui.CreatePopupMenu()
            self._submenu_handles.append(sub_hmenu)
            self._build_menu(sub_hmenu, item.submenu)
            flags = win32con.MF_POPUP
            if not item.enabled:
                flags |= win32con.MF_GRAYED
            win32gui.AppendMenu(hmenu, flags, sub_hmenu, item.label)
            continue

        # 普通菜单项
        flags = win32con.MF_STRING
        if not item.enabled:
            flags |= win32con.MF_GRAYED
        if item.checked:
            # radio 项和复选项都用 MF_CHECKED 显示 ✓ 标记
            flags |= win32con.MF_CHECKED
        cmd_id = next(self._id_counter)
        self._items_by_id[cmd_id] = item
        win32gui.AppendMenu(hmenu, flags, cmd_id, item.label)
```

**关键点**：
- separator 用 `MF_SEPARATOR`，第三参数填 0，第四参数填 ""（不能省）
- submenu 用 `MF_POPUP`，第三参数填 sub_hmenu（不是 cmd_id）
- 普通项 `MF_STRING`，第三参数填自增 cmd_id
- enabled / checked 是位掩码，用 `|=` 叠加，不能用 `=`

### 易错点专项 P1：TrackPopupMenu 五大坑

GPT-5.5 写菜单时这 5 个错误高频出现：

```python
# ❌ 坑 1：忘了 SetForegroundWindow
cmd = win32gui.TrackPopupMenu(hmenu, ..., hwnd, None)
# 现象：菜单弹出立刻消失或点击无反应

# ❌ 坑 2：用了 TPM_RETURNCMD 后还想等 WM_COMMAND
# TPM_RETURNCMD 直接返回 ID，不会发消息
if cmd == 0:
    # 不要在这里等消息！

# ❌ 坑 3：忘了 WM_NULL
# 不调 PostMessage(hwnd, WM_NULL, 0, 0) → 第二次右键卡住

# ❌ 坑 4：菜单 ID 用 0
# TrackPopupMenu 返回 0 表示用户取消，所以菜单 ID 不能是 0
# 用 MENU_ID_BASE = 1000 起步避开

# ❌ 坑 5：在错误线程调 TrackPopupMenu
# 必须在创建 hwnd 的同一线程调（即消息循环线程）
# TrayIcon 的 _wnd_proc 满足此条件，不要在 callback 内开新线程调
```

### 易错点专项 P2：set_menu 后右键消息分发

修改 TrayIcon._wnd_proc（已有）的 WM_RBUTTONUP 分支：

```python
# 在 TrayIcon 类内
def _wnd_proc(self, hwnd, msg, wparam, lparam):
    if msg == WM_TRAY:
        if lparam == win32con.WM_LBUTTONUP:
            self._defer_left_click()
        elif lparam == win32con.WM_LBUTTONDBLCLK:
            self._cancel_left_click_timer()
            self._safe_call(self.on_double_click)
        elif lparam == win32con.WM_RBUTTONUP:
            # 优先弹菜单
            if self._menu is not None:
                try:
                    pos = win32gui.GetCursorPos()  # (x, y) 屏幕坐标
                    self._menu.show(self.hwnd, pos[0], pos[1])
                except Exception:
                    get_app_logger(__name__).exception("弹出菜单失败")
            else:
                self._safe_call(self.on_right_click)
    elif msg == win32con.WM_DESTROY:
        win32gui.PostQuitMessage(0)
    return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)
```

**关键点**：
- `set_menu(None)` 必须能恢复原始 `on_right_click` 行为
- `self._menu = None` 在 `__init__` 中初始化
- `set_menu` 是线程不安全场景：用户从 GUI 线程调，但本任务允许（不会跨线程调用）

### 易错点专项 P3：菜单结构示例（菜单 11 项不要漏）

dev-steps 规定的完整菜单结构（执行者按此构建测试用例）：

```
镜合 (disabled)
─────
状态：运行中 (disabled)
开始/暂停同步
立即手动同步
─────
同步模式 ▸
  实时自动 (radio, checked)
  手动触发 (radio)
冲突处理 ▸
  时间戳优先 (radio, checked)
  用户选择 (radio)
删除策略 ▸
  移入回收站 (radio, checked)
  直接删除 (radio)
─────
同步文件夹对 ▸
  [当前 pair 列表，可空]
  ─
  管理文件夹对...
排除规则 ▸
  编辑排除规则...
─────
开机自启 (复选)
─────
日志级别 ▸
  DEBUG / INFO (radio, checked) / WARNING / ERROR
─────
打开日志目录
打开配置文件
─────
退出
```

**关键点**：
- 单选项的 `radio=True` 仅作业务标记，**显示**仍用 `checked=True`
- 顶部"镜合"和"状态：运行中"用 `enabled=False`（灰色不可点）
- 菜单项数量验证：顶层 11 项（含分隔线）+ 子菜单合计约 18 项

## 5. 验收标准

- [ ] `MenuItem` 数据类含 7 字段，使用 `field(default_factory=...)` 处理 list
- [ ] `TrayMenu` 类含 3 公共方法 + `MENU_ID_BASE` 常量
- [ ] `TrayIcon.set_menu()` 方法实现且类型注解完整
- [ ] 所有公共 API 有 docstring，含 Args/Returns/Raises
- [ ] 构造 TrayMenu(items=[]) 抛 ValueError
- [ ] update_item 找不到 label 抛 KeyError
- [ ] update_item 传入未知字段名抛 ValueError
- [ ] _wnd_proc 收 WM_RBUTTONUP 后：set_menu 已设 → 弹菜单；未设 → 调 on_right_click
- [ ] set_menu(None) 能恢复 on_right_click 行为
- [ ] 手动测试：右键托盘弹出 11 项一级菜单
- [ ] 手动测试：单击单选项后再次右键，选中项 ● 标记位置正确
- [ ] 手动测试：单击复选项（开机自启）勾选状态切换
- [ ] 手动测试：子菜单悬停展开
- [ ] 手动测试："打开日志目录"用 explorer 打开 `%APPDATA%\镜合\logs\`
- [ ] 手动测试："打开配置文件"用默认应用打开 `app.toml`
- [ ] 手动测试：菜单回调内 raise 异常不会让消息循环崩溃（_safe_call 隔离）
- [ ] 手动测试：连续右键 10 次菜单都正常显示（资源未泄漏）
- [ ] 单元测试覆盖：MenuItem 字段默认值、ValueError 边界、KeyError 边界、set_menu/None 切换
- [ ] 单元测试用 monkeypatch 替换 win32gui API 不依赖真实 GUI
- [ ] 文件 ≤ 300 行（如逼近：拆出 `tray_menu.py` 单独存放 MenuItem + TrayMenu）
- [ ] 函数 ≤ 50 行
- [ ] 无裸 print，无吞异常（所有 except 都 logger.exception）
- [ ] 测试结果：`pytest tests/unit/test_tray_menu.py -v` 全绿

## 6. 测试要点

### 单元测试 `tests/unit/test_tray_menu.py`（用 monkeypatch 不依赖真实 GUI）

- TrayMenu([]) → ValueError
- MenuItem() 默认值：label="", enabled=True, checked=False, separator=False, callback=None, submenu=None
- MenuItem 的 submenu 字段默认 None（不是共享 list）：两个 MenuItem 实例的 submenu is None
- update_item("不存在") → KeyError
- update_item("某项", unknown_field=1) → ValueError
- update_item 后 items[i] 字段已更新（验证 label / checked / enabled）
- update_item 在子菜单中查找：构造嵌套，update 子菜单项的 label
- _safe_call 内 callback 抛异常不冒泡
- TrayIcon._wnd_proc 收 WM_RBUTTONUP（lparam=WM_RBUTTONUP）：
  - set_menu 已设 → mock 的 menu.show 被调用一次
  - set_menu(None) → mock 的 on_right_click 被调用一次
- show() 流程（用 mock 替换 win32gui.CreatePopupMenu/AppendMenu/TrackPopupMenu/DestroyMenu）：
  - 验证 SetForegroundWindow 被调用
  - 验证 TrackPopupMenu 用 TPM_RIGHTBUTTON | TPM_RETURNCMD
  - 验证 PostMessage(hwnd, WM_NULL, 0, 0) 被调用
  - 验证返回 cmd 时对应 callback 被调用
  - 验证 DestroyMenu 被调用（hmenu + 所有 sub_hmenu）

### 手动测试 `tests/manual/menu_smoke.py`

构造完整 11 项菜单（按易错点 P3 的结构），每项 callback 用 print 标识：

```python
from src.gui.tray import TrayIcon, TrayMenu, MenuItem

items = [
    MenuItem(label="镜合", enabled=False),
    MenuItem(separator=True),
    MenuItem(label="状态：运行中", enabled=False),
    MenuItem(label="开始/暂停同步", callback=lambda: print("[切换运行]")),
    # ... 完整 11 项
]
menu = TrayMenu(items)
tray = TrayIcon(icon_path=..., on_double_click=lambda: print("[双击]"))
tray.show()
tray.set_menu(menu)
tray.run()
```

操作脚本 → 控制台应能看到对应日志；右键 10 次后内存稳定；关闭脚本无幽灵图标。

### 注意

- 单元测试 mock 列表：`win32gui.CreatePopupMenu`、`AppendMenu`、`TrackPopupMenu`（mock 返回值控制点击哪个 cmd）、`SetForegroundWindow`、`PostMessage`、`DestroyMenu`、`GetCursorPos`
- 手动测试无须 pytest，直接 `python tests/manual/menu_smoke.py`
- "打开日志目录" 用 `subprocess.Popen(["explorer", str(path)])`，不用 os.startfile（更可控）
- "打开配置文件" 用 `os.startfile(str(path))`（系统默认应用）

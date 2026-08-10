# 任务卡：3.1 托盘图标基础（Shell_NotifyIcon）

> 规划者：planner-window
> 创建时间：2026-05-19 09:19:39
> 任务卡版本：3.1-v1
> 对应开发步骤：docs/dev-steps/03-stage3-gui.md 步骤 3.1
> 执行者：GPT-5.5（详尽风格）

## 1. 任务范围

做：实现 `src/gui/tray.py` 的 `TrayIcon` 类（基于 pywin32 Shell_NotifyIcon）+ 手动验证脚本 `tests/manual/tray_smoke.py` + 在 `assets/icons/` 准备一个 16×16 ICO 占位图标。
不做：不做右键菜单（步骤 3.2）；不做状态轮询切换图标（步骤 3.3）；不做悬浮窗（步骤 3.4）；不做气泡通知（步骤 4.2）；不做图标设计（用任意 16×16 ICO 占位）。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 1.4 | `get_app_logger(name) -> logging.Logger`（用于异常日志） |
| 1.5 | main 入口骨架（本步骤暂不集成进 main，仅独立可跑） |

依赖已安装：`pywin32`（步骤 2.5 已装到 .venv）。

## 3. 接口契约

```python
from __future__ import annotations
import logging
import threading
from pathlib import Path
from typing import Callable, Optional

import win32gui
import win32con
import win32api

from src.logger import get_app_logger


# 自定义托盘消息（必须用 WM_USER + N，N >= 0）
WM_TRAY: int = win32con.WM_USER + 20

# 图标默认尺寸（Windows 任务栏标准）
ICON_SIZE: int = 16

# 单击防抖窗口（毫秒）：用于区分单击和双击的第一次抬起
SINGLE_CLICK_DEFER_MS: int = 500


class TrayIcon:
    """基于 Shell_NotifyIcon 的托盘图标。

    支持单击 / 双击 / 右键三种鼠标回调；可动态切换图标和 tooltip。
    使用方式：构造 → show() → run()（阻塞）；外部线程调 stop() 退出。
    """

    WND_CLASS_NAME: str = "镜合TrayWnd"
    NID_ID: int = 1  # 同一 hwnd 下的图标 ID

    def __init__(
        self,
        icon_path: Path,
        tooltip: str = "镜合",
        on_left_click: Optional[Callable[[], None]] = None,
        on_double_click: Optional[Callable[[], None]] = None,
        on_right_click: Optional[Callable[[], None]] = None,
    ) -> None:
        """
        Args:
            icon_path: ICO 文件路径（16×16），必须存在
            tooltip: 鼠标悬停提示文本，最长 127 字符
            on_left_click: 左键单击回调（无参数，无返回）；None 时忽略
            on_double_click: 双击回调；None 时忽略
            on_right_click: 右键单击回调；None 时忽略
        Raises:
            FileNotFoundError: icon_path 不存在
            ValueError: tooltip 超过 127 字符
        """

    def show(self) -> None:
        """注册图标到系统托盘。

        步骤：注册窗口类 → 创建隐藏窗口 → LoadImage 加载 ICO → Shell_NotifyIcon NIM_ADD。
        重复 show 是空操作（幂等）。

        Raises:
            OSError: Win32 调用失败时（含 GetLastError 信息）
        """

    def hide(self) -> None:
        """从系统托盘移除图标。

        步骤：Shell_NotifyIcon NIM_DELETE → DestroyWindow → UnregisterClass。
        未 show 时调用是空操作。
        """

    def set_icon(self, icon_path: Path) -> None:
        """切换图标。

        步骤：DestroyIcon 旧 hicon → LoadImage 新 ICO → Shell_NotifyIcon NIM_MODIFY。

        Args:
            icon_path: 新 ICO 路径，必须存在
        Raises:
            FileNotFoundError: icon_path 不存在
            RuntimeError: 未 show 状态下调用
        """

    def set_tooltip(self, text: str) -> None:
        """切换悬停提示文本。

        Args:
            text: 新提示文本，最长 127 字符
        Raises:
            ValueError: 超过 127 字符
            RuntimeError: 未 show 状态下调用
        """

    def run(self) -> None:
        """进入消息循环，阻塞当前线程直到 stop()。

        循环：PumpWaitingMessages + sleep(0.05)。
        Raises:
            RuntimeError: 未 show 状态下调用
        """

    def stop(self) -> None:
        """请求退出 run() 循环（线程安全）。

        设置内部 stop_flag；下次 PumpWaitingMessages 后退出。
        """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 用 pywin32 而非 pystray/infi.systray | 自实现 | dev-steps 明确要求；最少依赖；pywin32 已装 | 注意 win32gui.Shell_NotifyIcon 元组顺序：(hwnd, id, flags, msg, hicon, tip) |
| 创建隐藏窗口接收消息 | RegisterClass + CreateWindow（0,0,0,0 不可见） | 托盘消息必须发到 hwnd | 窗口类名同进程不能重复注册；UnregisterClass 在 hide 时调用 |
| LoadImage 路径参数 | 必须 `str(icon_path)` | pywin32 不接受 Path 对象 | 直接传 Path 会 TypeError |
| 单击与双击区分 | 单击回调延迟 SINGLE_CLICK_DEFER_MS 执行；双击触发时取消延迟 | Win32 单击和双击都会先发 WM_LBUTTONUP | 用 threading.Timer，双击时调 Timer.cancel() |
| stop_flag 线程安全 | `threading.Event` | run() 在主线程，stop() 可能从其他线程调 | 不要用普通布尔，跨线程不可见 |
| 幽灵图标清理 | show() 启动时先尝试 NIM_DELETE 旧 ID（吞 OSError） | 上次崩溃可能留残留 | 用 try/except OSError 包裹，错误码 ERROR_FILE_NOT_FOUND 是正常的 |
| icon_path 校验 | 构造和 set_icon 都检查 .exists() | 让错误尽早暴露 | LoadImage 失败 GetLastError 不直观 |
| tooltip 长度限制 | 127 字符（NOTIFYICONDATA tip 字段长度，扣 1 字节终止符） | Win32 限制 | 超长会被截断或注册失败 |
| WM_DESTROY 处理 | _wnd_proc 中 PostQuitMessage(0) | 标准 Win32 收尾 | 不调 PostQuitMessage 会留资源 |
| 消息循环 sleep | 50ms | 平衡响应性和 CPU | 不能 0（会占满一个核） |
| hicon 资源管理 | 内部记 _hicon，set_icon 和 hide 时 DestroyIcon | LoadImage 不自动释放 | 切换图标不释放旧 hicon 会泄漏 |
| 不使用 NIF_GUID | 用 ID=1（uID） | GUID 在 Windows 多用户下不稳 | NID 元组第二个参数是 ID，不是 GUID |
| 回调异常隔离 | 包 try/except，记 ERROR 日志，不让异常打穿消息循环 | 用户回调出错不应崩溃托盘 | except 后不要 raise（会让 wnd_proc 中断） |

### 关键 Win32 API 参考代码片段

```python
# 注册窗口类（show 内）
wc = win32gui.WNDCLASS()
wc.lpfnWndProc = self._wnd_proc
wc.lpszClassName = self.WND_CLASS_NAME
self._class_atom = win32gui.RegisterClass(wc)

# 创建隐藏窗口
self.hwnd = win32gui.CreateWindow(
    self._class_atom, "", 0,
    0, 0, 0, 0,  # x, y, w, h（不可见无所谓）
    0, 0, 0, None,
)

# 加载图标
self._hicon = win32gui.LoadImage(
    0, str(icon_path), win32con.IMAGE_ICON,
    ICON_SIZE, ICON_SIZE,
    win32con.LR_LOADFROMFILE,
)

# 添加托盘图标
flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
nid = (self.hwnd, self.NID_ID, flags, WM_TRAY, self._hicon, tooltip)
win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)

# 修改（set_icon / set_tooltip 时）
win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid)

# 删除（hide 时）
nid_del = (self.hwnd, self.NID_ID)
win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, nid_del)

# 消息循环
while not self._stop_flag.is_set():
    win32gui.PumpWaitingMessages()
    time.sleep(0.05)
```

### _wnd_proc 消息分发

```python
def _wnd_proc(self, hwnd, msg, wparam, lparam):
    if msg == WM_TRAY:
        if lparam == win32con.WM_LBUTTONUP:
            self._defer_left_click()       # 延迟 500ms 执行，等待可能的双击
        elif lparam == win32con.WM_LBUTTONDBLCLK:
            self._cancel_left_click_timer()
            self._safe_call(self.on_double_click)
        elif lparam == win32con.WM_RBUTTONUP:
            self._safe_call(self.on_right_click)
    elif msg == win32con.WM_DESTROY:
        win32gui.PostQuitMessage(0)
    return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)
```

---

## 4.1 GPT-5.5 易错点详解（必读）

> 以下 4 个点是托盘图标实现里最容易写错的地方。每个给出**骨架代码**（不是完整实现，内部 `_xxx` 还要执行者补全），照此模式写就不会踩坑。

### 易错点 A：单击 / 双击区分必须用 Timer 推迟单击

**错误示范**（GPT-5.5 经常写出来的）：
```python
# ❌ 错的：双击会先触发 on_left_click 一次（因为 Win32 先发 LBUTTONUP 再发 LBUTTONDBLCLK）
elif lparam == win32con.WM_LBUTTONUP:
    self.on_left_click()
```

**正确骨架**：
```python
def __init__(self, ...):
    ...
    self._left_click_timer: Optional[threading.Timer] = None
    self._timer_lock = threading.Lock()

def _defer_left_click(self) -> None:
    """延迟 SINGLE_CLICK_DEFER_MS 后调用 on_left_click，期间若双击发生会被取消。"""
    with self._timer_lock:
        # 如果上一个 timer 还活着，先取消（极快连击场景）
        if self._left_click_timer is not None:
            self._left_click_timer.cancel()
        self._left_click_timer = threading.Timer(
            SINGLE_CLICK_DEFER_MS / 1000.0,
            self._fire_left_click,
        )
        self._left_click_timer.daemon = True
        self._left_click_timer.start()

def _cancel_left_click_timer(self) -> None:
    """双击触发时调用，取消即将执行的单击。"""
    with self._timer_lock:
        if self._left_click_timer is not None:
            self._left_click_timer.cancel()
            self._left_click_timer = None

def _fire_left_click(self) -> None:
    """Timer 到期时实际执行单击回调。注意此函数在 Timer 线程，不是主消息线程。"""
    with self._timer_lock:
        self._left_click_timer = None
    self._safe_call(self.on_left_click)
```

**关键点**：
- Timer 必须保存为 `self._left_click_timer`，否则双击时无法 cancel
- Timer 操作必须加锁（多线程：主线程 wnd_proc 启 Timer，Timer 线程到期回调）
- Timer 是 daemon 线程，主程序退出不会被它阻塞
- `_fire_left_click` 在 Timer 线程执行，里面调用户 callback 也在 Timer 线程——这是合规的（用户 callback 不能访问 hwnd 资源即可）

### 易错点 B：资源清理顺序固定，错一步就泄漏

**正确顺序**（hide 内必须按此顺序）：
```python
def hide(self) -> None:
    if not self._shown:
        return
    log = get_app_logger(__name__)
    # 1. 先取消单击 timer，防止 hide 后还触发回调
    self._cancel_left_click_timer()

    # 2. 删除托盘图标（Shell_NotifyIcon NIM_DELETE）
    try:
        win32gui.Shell_NotifyIcon(
            win32gui.NIM_DELETE,
            (self.hwnd, self.NID_ID),
        )
    except OSError as e:
        log.warning("Shell_NotifyIcon NIM_DELETE 失败：%s", e)

    # 3. 释放图标句柄
    if self._hicon:
        try:
            win32gui.DestroyIcon(self._hicon)
        except OSError as e:
            log.warning("DestroyIcon 失败：%s", e)
        self._hicon = None

    # 4. 销毁窗口
    if self.hwnd:
        try:
            win32gui.DestroyWindow(self.hwnd)
        except OSError as e:
            log.warning("DestroyWindow 失败：%s", e)
        self.hwnd = None

    # 5. 注销窗口类（同进程下次 show 才能再次 RegisterClass）
    if self._class_atom:
        try:
            win32gui.UnregisterClass(self._class_atom, 0)
        except OSError as e:
            log.warning("UnregisterClass 失败：%s", e)
        self._class_atom = None

    self._shown = False
```

**关键点**：
- 顺序不能调换：先 NIM_DELETE 让图标消失（用户体感优先），再销毁底层资源
- 每一步都用 try/except 包住，**不要让前面步骤失败导致后面步骤跳过**
- 异常只记 warning，不抛出（hide 是清理操作，必须尽力执行）
- 全部 None 化，便于幂等：hide 已 hide 过的对象不出错

### 易错点 C：show 时清理可能存在的幽灵图标

```python
def show(self) -> None:
    if self._shown:
        return  # 幂等

    # 在注册之前，尝试删除可能残留的同 ID 图标（上次崩溃残留）
    # 不能用 self.hwnd（还没创建），但 NID_ID 在同进程下唯一即可
    # 实际上这一步可以跳过——上次进程崩溃后 hwnd 已经无效，系统会自动清理图标
    # 仅在 NIM_ADD 失败时再 fallback NIM_DELETE 后重试一次

    # 1. 注册窗口类（同名同进程已注册会抛 error 1410，捕获后继续）
    wc = win32gui.WNDCLASS()
    wc.lpfnWndProc = self._wnd_proc
    wc.lpszClassName = self.WND_CLASS_NAME
    try:
        self._class_atom = win32gui.RegisterClass(wc)
    except win32gui.error as e:
        # 1410 = ERROR_CLASS_ALREADY_EXISTS
        if getattr(e, "winerror", None) == 1410:
            self._class_atom = self.WND_CLASS_NAME  # 用类名串字符串作 atom
        else:
            raise

    # 2. 创建隐藏窗口
    self.hwnd = win32gui.CreateWindow(
        self._class_atom, "", 0, 0, 0, 0, 0, 0, 0, 0, None,
    )

    # 3. 加载图标
    self._hicon = win32gui.LoadImage(
        0, str(self._icon_path), win32con.IMAGE_ICON,
        ICON_SIZE, ICON_SIZE, win32con.LR_LOADFROMFILE,
    )

    # 4. 添加到托盘
    flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
    nid = (self.hwnd, self.NID_ID, flags, WM_TRAY, self._hicon, self._tooltip)
    win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)

    self._shown = True
```

**关键点**：
- `RegisterClass` 同进程同名第二次会抛 error code 1410，必须捕获后用类名字符串当 atom 用
- `_shown` 标记保证幂等
- 失败时执行者要决定是否回滚已经做的步骤（建议：失败抛 OSError，由调用方决定）

### 易错点 D：回调异常必须隔离，否则消息循环会崩

```python
def _safe_call(self, callback: Optional[Callable[[], None]]) -> None:
    """安全调用用户回调，异常被吞并记日志。"""
    if callback is None:
        return
    try:
        callback()
    except Exception:
        # 必须记完整 traceback，否则 GUI 问题难定位
        get_app_logger(__name__).exception("托盘回调异常")
```

**关键点**：
- `except Exception:`（不写裸 `except:`，否则连 KeyboardInterrupt 都吞）
- 用 `log.exception(...)` 自动带 traceback
- 异常吞了不重抛——回调挂了不应让消息循环崩
- 这不算"吞异常"红线（已经记 log 了，符合"要么处理要么 raise"中的"处理"）

### 易错点 E：stop() 必须是线程安全的

```python
def __init__(self, ...):
    ...
    self._stop_flag = threading.Event()

def run(self) -> None:
    if not self._shown:
        raise RuntimeError("调用 run() 前必须先 show()")
    while not self._stop_flag.is_set():
        win32gui.PumpWaitingMessages()
        time.sleep(0.05)

def stop(self) -> None:
    """从任意线程安全调用。"""
    self._stop_flag.set()
```

**关键点**：
- 用 `threading.Event` 不是布尔（CPython GIL 下布尔虽然原子，但语义上 Event 更明确）
- `run()` 退出后**不**自动调 hide，由调用方控制（让 stop / hide 解耦）
- 主线程在 run 内每 50ms 醒一次，stop() 后最多延迟 100ms 退出

### 易错点 F：占位 ICO 文件如何准备（不要自己生成）

GPT-5.5 经常想"自己用 PIL 生成 ICO"或"复制 .png 改后缀"——**两种都会失败**：
- PIL 生成的 ICO 兼容性差，LoadImage 可能加载失败
- 改后缀的 .png 不是 ICO 格式，LoadImage 直接 GetLastError

**正确做法**：用 PowerShell 从 Windows 系统 DLL 提取一个：

```powershell
# 从 shell32.dll 提取第 1 个图标，保存为 16x16 ICO
Add-Type -AssemblyName System.Drawing
$path = "$env:WINDIR\System32\shell32.dll"
$icon = [System.Drawing.Icon]::ExtractAssociatedIcon($path)
# 缩放到 16x16
$bmp = New-Object System.Drawing.Bitmap 16, 16
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.DrawIcon($icon, (New-Object System.Drawing.Rectangle 0, 0, 16, 16))
$g.Dispose()
$hIcon = $bmp.GetHicon()
$ico = [System.Drawing.Icon]::FromHandle($hIcon)
$fs = New-Object System.IO.FileStream "assets\icons\idle.ico", Create
$ico.Save($fs)
$fs.Close()
$bmp.Dispose()
```

**或者更简单**：直接让用户从 https://icons8.com/icons 下载一个 16×16 ICO 放入 `assets/icons/idle.ico`。

**最简兜底**：如果上述都失败，可以临时用 `win32gui.LoadIcon(0, win32con.IDI_APPLICATION)` 加载系统默认图标作为 fallback——但**仅作为 ICO 加载失败时的降级**，不是正式产物：

```python
try:
    self._hicon = win32gui.LoadImage(
        0, str(self._icon_path), win32con.IMAGE_ICON,
        ICON_SIZE, ICON_SIZE, win32con.LR_LOADFROMFILE,
    )
except Exception as e:
    get_app_logger(__name__).warning(
        "加载 ICO 失败 (%s)，降级到系统默认图标", e,
    )
    self._hicon = win32gui.LoadIcon(0, win32con.IDI_APPLICATION)
```

执行者按以下顺序处理 ICO：
1. 优先用 PowerShell 从 shell32.dll 提取（命令见上）
2. 失败 → 在代码里加 fallback 到 IDI_APPLICATION（保底能跑）
3. 任何情况下 `assets/icons/idle.ico` 文件**必须存在**（哪怕是 0 字节占位，让 .gitignore 不把目录排掉）

## 5. 验收标准

- [ ] `src/gui/tray.py` 存在，含 `TrayIcon` 类（7 个公共方法）+ 模块级常量 `WM_TRAY`、`ICON_SIZE`、`SINGLE_CLICK_DEFER_MS`
- [ ] 所有公共方法有类型注解 + docstring
- [ ] 构造时传入不存在的 icon_path 抛 FileNotFoundError
- [ ] 构造时 tooltip > 127 字符抛 ValueError
- [ ] `show()` 后系统托盘出现图标（手动观察）
- [ ] `show()` 是幂等的（重复调用不出错）
- [ ] 鼠标悬停图标显示 tooltip
- [ ] 左键单击 → 触发 on_left_click（**且不会**因为双击触发两次）
- [ ] 左键双击 → 触发 on_double_click（**不是** on_left_click 两次）
- [ ] 右键单击 → 触发 on_right_click
- [ ] `set_icon(新路径)` 后系统托盘图标立即更新
- [ ] `set_icon` 不存在路径抛 FileNotFoundError
- [ ] `set_icon` / `set_tooltip` 在未 show 时抛 RuntimeError
- [ ] `set_tooltip > 127` 字符抛 ValueError
- [ ] `hide()` 后图标消失
- [ ] `hide()` 后再 `show()` 能重新显示
- [ ] `stop()` 能从其他线程调用，主线程 run() 在 ≤ 100ms 内退出
- [ ] 程序正常退出后无幽灵图标残留
- [ ] 回调内 raise 异常不会让消息循环崩溃（被 try/except 隔离，记 ERROR 日志）
- [ ] 切换图标多次后无 hicon 资源泄漏（每次 set_icon 都 DestroyIcon 旧的）
- [ ] LoadImage 失败时降级到 `LoadIcon(0, IDI_APPLICATION)` 并记 WARNING（见易错点 F）
- [ ] `assets/icons/` 下有占位 ICO 文件（如 `idle.ico`，16×16；或保留空文件让 fallback 生效）
- [ ] `tests/manual/tray_smoke.py` 存在且能通过 `python tests/manual/tray_smoke.py` 启动
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行
- [ ] 无裸 print（手动测试脚本可用 print，业务模块不用）
- [ ] 无吞异常（回调隔离的 try/except 必须 logging.error 记录）

## 6. 测试要点

本步骤是 GUI 模块，难做单元测试，以**手动测试 + 关键骨架单元测试**结合：

### 手动验证（运行 `python tests/manual/tray_smoke.py`）

按顺序操作并核对：
- 启动后看到托盘图标（idle.ico 显示）
- 鼠标悬停显示 "镜合 测试" tooltip
- **单击一次** → 等 500ms 后控制台打印 `[左键]`（**只一次**）
- **快速双击** → 控制台打印 `[双击]`（**不出现 [左键]**）
- **右键** → 立即打印 `[右键]`
- 关闭脚本后图标消失（**确认 30 秒后任务栏区域无残留幽灵**）

### 单元测试 `tests/unit/test_tray.py`（必做，验证骨架正确性）

用 monkeypatch 替换 win32 API，重点测以下几条（不需要真实 GUI）：

- `TrayIcon(不存在路径)` → FileNotFoundError
- `TrayIcon(tooltip="x"*200)` → ValueError
- `TrayIcon(icon).set_icon(...)` 在未 show 时 → RuntimeError
- `TrayIcon(icon).set_tooltip(...)` 在未 show 时 → RuntimeError
- `TrayIcon(icon).set_tooltip("x"*200)` 在 show 后 → ValueError
- `WM_TRAY` 常量值 == win32con.WM_USER + 20
- `ICON_SIZE` 常量 == 16
- `SINGLE_CLICK_DEFER_MS` 常量 == 500
- 重复 show 不抛异常（幂等）
- 重复 hide 不抛异常（幂等）
- show → hide → show 能重新启动（资源释放干净）
- stop() 在 show 之前调用不抛异常
- 单击 timer 行为（见下方专项）

### 单击 / 双击区分专项单元测试（关键骨架测试）

```python
def test_single_click_after_defer(monkeypatch):
    """单击后等待 SINGLE_CLICK_DEFER_MS 应触发回调一次。"""
    # mock 所有 win32 API
    ...
    fired = []
    tray = TrayIcon(icon, on_left_click=lambda: fired.append(1))
    tray._shown = True  # 跳过 show
    tray._defer_left_click()
    # 立即检查：还没到时间，回调未触发
    assert len(fired) == 0
    time.sleep(0.6)  # 大于 SINGLE_CLICK_DEFER_MS / 1000
    assert len(fired) == 1


def test_double_click_cancels_single(monkeypatch):
    """双击触发前若调 _cancel_left_click_timer，单击回调不触发。"""
    ...
    fired_single = []
    fired_double = []
    tray = TrayIcon(
        icon,
        on_left_click=lambda: fired_single.append(1),
        on_double_click=lambda: fired_double.append(1),
    )
    tray._shown = True
    tray._defer_left_click()
    time.sleep(0.05)  # 模拟 LBUTTONUP 后立刻收到 LBUTTONDBLCLK
    tray._cancel_left_click_timer()
    tray._safe_call(tray.on_double_click)
    time.sleep(0.6)
    assert len(fired_single) == 0  # 单击被取消
    assert len(fired_double) == 1


def test_safe_call_swallows_exception(monkeypatch):
    """回调异常不会冒泡。"""
    def bad_callback():
        raise RuntimeError("boom")
    tray = TrayIcon(icon, on_left_click=bad_callback)
    tray._safe_call(tray.on_left_click)  # 不抛异常即通过
```

### 注意

- 单元测试用 monkeypatch 把 `win32gui.Shell_NotifyIcon`、`win32gui.RegisterClass`、`win32gui.CreateWindow`、`win32gui.LoadImage`、`win32gui.DestroyWindow`、`win32gui.UnregisterClass`、`win32gui.DestroyIcon` 全部替换为 mock（返回任意非 0 值即可）
- 手动脚本必须用 `if __name__ == "__main__"` 守护
- 占位 ICO：先尝试用易错点 F 的 PowerShell 命令准备真实 ICO；若失败，留空文件让代码 fallback 到 IDI_APPLICATION
- 测试中 sleep(0.6) 是为了等 Timer 到期，必要时可缩短 SINGLE_CLICK_DEFER_MS 来加速测试（用 monkeypatch 改常量）

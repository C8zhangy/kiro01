# 阶段三：界面（纯托盘模式）

> 8 个步骤，目标：用 pywin32 自实现 Shell_NotifyIcon 托盘 + 双击悬浮窗 + 4 类弹窗，所有设置通过托盘右键菜单完成。

---

## 步骤 3.1 — 托盘图标基础（Shell_NotifyIcon）

### ① 目标
用 pywin32 创建一个能在系统右下角显示的托盘图标，处理基本的鼠标消息（左键单击、双击、右键）。

### ② 前置依赖
1.4（日志）、1.5（main 入口骨架）。

### ③ 产出物

`src/gui/tray.py`（part 1）：

```python
class TrayIcon:
    """基于 Shell_NotifyIcon 的托盘图标，支持单击/双击/右键回调"""
    
    def __init__(self,
                 icon_path: Path,
                 tooltip: str = "镜合",
                 on_left_click: Callable | None = None,
                 on_double_click: Callable | None = None,
                 on_right_click: Callable | None = None): ...
    
    def show(self) -> None:
        """注册图标到系统托盘"""
    
    def hide(self) -> None:
        """从系统托盘移除图标"""
    
    def set_icon(self, icon_path: Path) -> None:
        """切换图标（用于状态变化）"""
    
    def set_tooltip(self, text: str) -> None:
        """切换鼠标悬停提示"""
    
    def run(self) -> None:
        """进入消息循环，阻塞主线程"""
    
    def stop(self) -> None:
        """优雅退出消息循环"""
```

### ④ 实现要点

**关键 Win32 API 调用**：
```python
import win32gui, win32con, win32api

WM_TRAY = win32con.WM_USER + 20

# 1. 创建不可见窗口接收托盘消息
wc = win32gui.WNDCLASS()
wc.lpfnWndProc = self._wnd_proc
wc.lpszClassName = "镜合TrayWnd"
class_atom = win32gui.RegisterClass(wc)
self.hwnd = win32gui.CreateWindow(
    class_atom, "", 0, 0, 0, 0, 0, 0, 0, 0, None)

# 2. 加载图标
self._hicon = win32gui.LoadImage(
    0, str(icon_path), win32con.IMAGE_ICON,
    16, 16, win32con.LR_LOADFROMFILE)

# 3. 添加到托盘
flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
nid = (self.hwnd, 0, flags, WM_TRAY, self._hicon, tooltip)
win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)

# 4. 消息循环
def run(self):
    while not self._stop:
        win32gui.PumpWaitingMessages()
        time.sleep(0.05)
```

**消息处理**：
```python
def _wnd_proc(self, hwnd, msg, wparam, lparam):
    if msg == WM_TRAY:
        if lparam == win32con.WM_LBUTTONUP:
            self._on_left_click()
        elif lparam == win32con.WM_LBUTTONDBLCLK:
            self._on_double_click()
        elif lparam == win32con.WM_RBUTTONUP:
            self._on_right_click()
    elif msg == win32con.WM_DESTROY:
        win32gui.PostQuitMessage(0)
    return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)
```

**资源清理**：`hide()` 调用 `Shell_NotifyIcon(NIM_DELETE, nid)`，`stop()` 销毁窗口

### ⑤ 验收标准
- [ ] 程序启动后右下角出现托盘图标
- [ ] 鼠标悬停显示 tooltip "镜合"
- [ ] 左键单击触发 `on_left_click` 回调
- [ ] 左键双击触发 `on_double_click` 回调（**不是** 两次单击）
- [ ] 右键单击触发 `on_right_click` 回调
- [ ] `set_icon` 切换图标后系统托盘立即更新
- [ ] 程序退出后托盘图标立即消失（不留"幽灵图标"）

### ⑥ 验证方法

手动验证脚本 `tests/manual/tray_smoke.py`：

```python
from pathlib import Path
from src.gui.tray import TrayIcon

def main():
    tray = TrayIcon(
        icon_path=Path("assets/icons/idle.ico"),
        tooltip="镜合 测试",
        on_left_click=lambda: print("[左键]"),
        on_double_click=lambda: print("[双击]"),
        on_right_click=lambda: print("[右键]"),
    )
    tray.show()
    tray.run()  # 用户操作后控制台打印对应日志

if __name__ == "__main__":
    main()
```

操作后控制台应能看到 `[左键]` `[双击]` `[右键]` 对应输出。

### ⑦ 风险与注意
- pywin32 的 `LoadImage` 必须传字符串路径，传 Path 对象会报错
- 单击和双击的区分：Windows 会先发 `WM_LBUTTONUP` 再发 `WM_LBUTTONDBLCLK`，单击回调里 `time.sleep(0.5)` 等双击窗口期再执行（或自己用计时器去重）
- 托盘图标必须 16×16 ICO 格式（其他尺寸会被系统拉伸模糊）
- 程序异常退出（kill -9）会留下幽灵图标，下次启动需要 `Shell_NotifyIcon(NIM_DELETE, ...)` 强制清理之前残留
- pywin32 在 PyInstaller `--onefile` 模式下 hidden import 需要显式声明（参见阶段六）

---

## 步骤 3.2 — 托盘右键菜单与状态切换

### ① 目标
实现完整的右键菜单（设计稿中 11 个菜单项），支持单选项、复选项、子菜单，菜单点击后调用回调。

### ② 前置依赖
3.1。

### ③ 产出物

`src/gui/tray.py`（part 2，扩展）：

```python
class MenuItem:
    """菜单项抽象"""
    label: str
    callback: Callable | None
    enabled: bool = True
    checked: bool = False
    radio: bool = False
    submenu: list['MenuItem'] | None = None
    separator: bool = False

class TrayMenu:
    def __init__(self, items: list[MenuItem]): ...
    def show(self, hwnd: int, x: int, y: int) -> None:
        """在指定屏幕坐标弹出菜单"""
    def update_item(self, label: str, **kwargs) -> None:
        """动态更新某项（如切换勾选状态）"""

class TrayIcon:
    def set_menu(self, menu: TrayMenu) -> None: ...
```

### ④ 实现要点

**Win32 菜单 API**：
```python
import win32gui, win32con

def show(self, hwnd, x, y):
    hmenu = win32gui.CreatePopupMenu()
    self._build_menu(hmenu, self.items)
    
    win32gui.SetForegroundWindow(hwnd)  # 重要：否则菜单不响应
    cmd = win32gui.TrackPopupMenu(
        hmenu, win32con.TPM_RIGHTBUTTON | win32con.TPM_RETURNCMD,
        x, y, 0, hwnd, None)
    win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)  # 让菜单关闭
    
    if cmd > 0:
        self.items_by_id[cmd].callback()

def _build_menu(self, hmenu, items):
    for item in items:
        if item.separator:
            win32gui.AppendMenu(hmenu, win32con.MF_SEPARATOR, 0, "")
        elif item.submenu:
            sub = win32gui.CreatePopupMenu()
            self._build_menu(sub, item.submenu)
            win32gui.AppendMenu(hmenu, win32con.MF_POPUP, sub, item.label)
        else:
            flags = win32con.MF_STRING
            if not item.enabled: flags |= win32con.MF_GRAYED
            if item.checked: flags |= win32con.MF_CHECKED
            cmd_id = self._next_id()
            self.items_by_id[cmd_id] = item
            win32gui.AppendMenu(hmenu, flags, cmd_id, item.label)
```

**状态切换**：菜单是动态构建的（每次右键重新生成），不需要在内存里维护状态对象。回调函数中改 config，下次菜单弹出时自动反映新状态。

**菜单结构**（来自 implementation-plan.md 4.1 节）：
```
镜合（disabled）
─────
状态：运行中（disabled）
开始/暂停同步
立即手动同步
─────
同步模式 ▸
  实时自动 / 手动触发
冲突处理 ▸
  时间戳优先 / 用户选择
删除策略 ▸
  移入回收站 / 直接删除
─────
同步文件夹对 ▸
  [当前所有 pair 列表]
  管理文件夹对...
排除规则 ▸
  编辑排除规则...
─────
开机自启（复选）
─────
日志级别 ▸
  DEBUG/INFO/WARNING/ERROR
─────
打开日志目录
打开配置文件
─────
退出
```

### ⑤ 验收标准
- [ ] 右键托盘弹出菜单，包含完整 11 个一级菜单项
- [ ] 点击"开始/暂停同步"，菜单文本和图标状态切换
- [ ] 单选项（同步模式、冲突处理、删除策略、日志级别）当前选中项有 ● 标记
- [ ] 复选项（开机自启）选中状态有 ✓ 标记
- [ ] 子菜单悬停展开
- [ ] 子菜单中点击单选项后立即生效（再次打开菜单选中位置正确）
- [ ] "打开日志目录"用资源管理器打开 `%APPDATA%\镜合\logs\`
- [ ] "打开配置文件"用默认编辑器打开 `app.toml`
- [ ] "退出"触发 main 的 shutdown 流程

### ⑥ 验证方法

手动测试 `tests/manual/menu_smoke.py`：构造完整菜单，每个菜单项点击后打印日志。

### ⑦ 风险与注意
- `SetForegroundWindow` 必须调用，否则菜单弹出后立即失去焦点（点击无效）
- 中文菜单文本必须用 unicode（pywin32 的 `AppendMenu` 在某些版本需要 `AppendMenuW`）
- 菜单 ID 不能重复，用自增 ID 池管理
- 菜单弹出时不能阻塞主线程过久，回调里耗时操作必须放后台线程
- 子菜单超过 3 级会让用户难以操作，本项目最多 2 级

---

## 步骤 3.3 — 双击事件与图标状态轮询

### ① 目标
完善双击逻辑（区分单击和双击），以及根据 SyncManager 状态自动切换图标和 tooltip。

### ② 前置依赖
3.1、3.2、2.9（manager.get_stats）。

### ③ 产出物

`src/gui/tray.py`（part 3，扩展）：

```python
class TrayApp:
    """整合 TrayIcon + 状态轮询 + 业务回调"""
    
    def __init__(self, manager: SyncManager, config: Config): ...
    def run(self) -> None: ...
    def stop(self) -> None: ...
    def _on_double_click(self) -> None:
        """切换悬浮窗显示/隐藏"""
    def _status_poll_loop(self) -> None:
        """后台线程：根据 manager 状态切换图标"""
```

**资源**：
- `assets/icons/idle.ico` — 空闲图标
- `assets/icons/syncing.ico` — 同步中
- `assets/icons/paused.ico` — 已暂停
- `assets/icons/error.ico` — 有错误

### ④ 实现要点

**双击 vs 单击**：本项目目前不需要单击行为，可以直接把 `WM_LBUTTONDBLCLK` 转给业务回调。如果将来需要单击，用 500ms 延迟判断。

**状态轮询**（独立线程）：
```python
def _status_poll_loop(self):
    last_state = None
    while not self._stop:
        state = self._compute_state()  # 从 manager 算出当前状态
        if state != last_state:
            self.icon.set_icon(self._icon_path(state))
            self.icon.set_tooltip(self._tooltip(state))
            last_state = state
        time.sleep(0.5)

def _compute_state(self) -> str:
    if not self.manager.is_running():
        return "paused"
    if self.manager.has_error():
        return "error"
    if self.manager.has_active_sync():
        return "syncing"
    return "idle"
```

**tooltip 信息**：
- idle: "镜合 — 运行中"
- syncing: "镜合 — 正在同步 (3/27)"
- paused: "镜合 — 已暂停"
- error: "镜合 — 有错误，点击查看"

### ⑤ 验收标准
- [ ] 双击托盘图标弹出悬浮窗
- [ ] 再次双击关闭悬浮窗
- [ ] 同步空闲时图标为 idle.ico
- [ ] 大文件复制时图标变 syncing.ico
- [ ] 用户暂停后图标变 paused.ico
- [ ] 有未处理错误时图标变 error.ico
- [ ] tooltip 文本随状态更新（同步进度可见）
- [ ] 状态轮询不影响 CPU（< 1%）

### ⑥ 验证方法

手动测试：
1. 启动程序 → 图标 idle
2. 复制一个大文件到 A 文件夹 → 图标变 syncing
3. 复制完成 → 图标恢复 idle
4. 菜单点暂停 → 图标变 paused
5. 双击图标 → 悬浮窗弹出（先用占位窗口测试）
6. 再次双击 → 悬浮窗关闭

### ⑦ 风险与注意
- 状态轮询线程要 `daemon=True`，否则程序退不了
- 切换图标用 `Shell_NotifyIcon(NIM_MODIFY, ...)`，不能 `NIM_DELETE` 后 `NIM_ADD`（图标位置会跳）
- 频繁切换图标（如同步中文件快速切换 idle/syncing）会闪烁，加 0.5 秒去抖
- 悬浮窗状态由 TrayApp 维护（self.float_window 引用），不能在多处创建实例

---

## 步骤 3.4 — 动效悬浮窗

### ① 目标
双击托盘后弹出 220×220 无边框窗口，显示帧动画 + 当前同步状态文字。

### ② 前置依赖
3.3。

### ③ 产出物

`src/gui/float_window.py`：

```python
class FloatWindow:
    def __init__(self, manager: SyncManager): ...
    def show(self) -> None: ...
    def close(self) -> None: ...
    def is_alive(self) -> bool: ...
```

**资源**：
- `assets/anim/idle/frame_*.png` — 空闲帧（5~10 帧）
- `assets/anim/syncing/frame_*.png` — 同步动画（10~15 帧，文件移动效果）
- `assets/anim/paused/frame_0.png` — 单帧
- `assets/anim/error/frame_0.png` — 单帧

### ④ 实现要点

**窗口创建**：
```python
def show(self):
    self.root = tk.Tk()
    self.root.overrideredirect(True)         # 无边框
    self.root.attributes('-topmost', True)   # 置顶
    self.root.attributes('-alpha', 0.95)     # 轻微透明
    self.root.attributes('-toolwindow', True) # 不在任务栏显示
    
    # 定位到屏幕右下角（托盘附近）
    sw = self.root.winfo_screenwidth()
    sh = self.root.winfo_screenheight()
    w, h = 220, 220
    self.root.geometry(f"{w}x{h}+{sw-w-20}+{sh-h-60}")
    
    self.canvas = tk.Canvas(self.root, width=w, height=h, highlightthickness=0)
    self.canvas.pack()
    
    self._load_frames()
    self._anim_loop()
    self._stats_loop()
    
    self.root.mainloop()
```

**动画循环**：
```python
def _anim_loop(self):
    if self._closed: return
    state = self.manager.get_state()  # idle/syncing/paused/error
    frames = self.frames[state]
    
    self.canvas.delete("anim")
    self.canvas.create_image(110, 90, image=frames[self.frame_idx], tags="anim")
    self.frame_idx = (self.frame_idx + 1) % len(frames)
    
    self.root.after(100, self._anim_loop)  # 10fps

def _stats_loop(self):
    if self._closed: return
    stats = self.manager.get_stats()
    self.canvas.delete("text")
    self.canvas.create_text(
        110, 170,
        text=f"今日同步：{stats.today_count} 个\n上次：{stats.last_sync}",
        tags="text", font=("微软雅黑", 9))
    self.root.after(500, self._stats_loop)
```

**关闭逻辑**：
- TrayApp 持有 `self.float_window` 引用
- 双击时若 `float_window.is_alive()` → 调用 `close()`
- close 必须在 GUI 线程，用 `self.root.after(0, self._do_close)` 切线程

### ⑤ 验收标准
- [ ] 双击托盘弹出 220×220 无边框窗口
- [ ] 窗口位置贴近屏幕右下角（托盘附近）
- [ ] 窗口不在任务栏显示
- [ ] 窗口轻微透明（alpha 0.95）
- [ ] idle 状态显示静态/微动图标
- [ ] 同步中显示文件移动动画
- [ ] 动画帧率 10fps，流畅不卡顿
- [ ] 文字区显示"今日同步 N 个"和"上次：时间"
- [ ] 状态变化时动画自动切换
- [ ] 再次双击托盘关闭悬浮窗
- [ ] 关闭后 1 秒内 GUI 线程退出干净

### ⑥ 验证方法

```cmd
python tests\manual\float_window_smoke.py
```

预期：双击图标 → 弹出动画窗口；同步文件时观察动画切换；再次双击关闭。

### ⑦ 风险与注意
- tkinter 不能跨线程操作 UI，`get_stats` 在 GUI 线程调用安全（manager 内部加锁）
- `mainloop()` 会阻塞调用线程，必须在独立线程运行（不能在 TrayApp 主线程）
- PIL `ImageTk.PhotoImage` 必须在 mainloop 线程创建，跨线程会报错
- PNG 帧文件加载到内存后保留引用（否则 GC 后图片消失，画面变白）
- `overrideredirect(True)` 后窗口不响应 ALT+F4，必须自己处理关闭
- alpha 透明在某些显卡驱动下闪烁，可改为 `attributes('-alpha', 1.0)`（不透明）兜底

---

## 步骤 3.5 — 文件夹对管理弹窗

### ① 目标
让用户能添加、编辑、删除同步文件夹对，并选择启用/禁用。

### ② 前置依赖
2.9（manager 的 add_pair/remove_pair）。

### ③ 产出物

`src/gui/dialogs.py`（part 1）：

```python
class FolderPairDialog:
    def __init__(self, manager: SyncManager): ...
    def show(self) -> None:
        """模态弹窗，用户操作后阻塞返回"""
```

### ④ 实现要点

**布局**（tkinter）：
```
┌──────────────────────────────────────┐
│ 管理同步文件夹对                  [×] │
├──────────────────────────────────────┤
│ ┌──────────────────────────────────┐ │
│ │ ☑ A: D:\Work    ↔  B: E:\Backup │ │
│ │ ☑ A: F:\Photos  ↔  B: G:\Mirror │ │
│ │ ☐ A: ...        ↔  B: ...       │ │
│ └──────────────────────────────────┘ │
│ [新增] [编辑] [删除]                 │
│                       [确定] [取消]  │
└──────────────────────────────────────┘
```

**控件**：
- 列表用 `ttk.Treeview`（columns=enabled, folder_a, folder_b）
- 新增按钮 → 弹"选择文件夹A"和"选择文件夹B"对话框（`filedialog.askdirectory`）
- 编辑按钮 → 同上但带回填
- 删除按钮 → 弹确认对话框（`messagebox.askyesno`）

**校验**：
- 不允许 A 和 B 是同一文件夹
- 不允许 A 是 B 的子目录或反之（避免无限嵌套）
- 不允许两个 pair 之间有路径包含关系

**确定时**：
- 已删除的 pair：`manager.remove_pair`
- 新增的 pair：`manager.add_pair` → 触发首次同步弹窗（步骤 3.6）
- 修改的 pair：先删后加（路径变了视为新 pair，重新首次同步）

### ⑤ 验收标准
- [ ] 弹窗显示当前所有 pair，启用状态准确
- [ ] "新增"流程：选 A 文件夹 → 选 B 文件夹 → 列表新增一行
- [ ] "编辑"流程：选中一行点编辑，路径预填到对话框
- [ ] "删除"流程：弹确认，确认后从列表移除
- [ ] 复选框切换 enabled 状态，立即生效
- [ ] A 和 B 是同一文件夹时报错提示
- [ ] A 是 B 的父目录时报错提示
- [ ] 点"确定"后变更生效（manager 中状态更新）
- [ ] 点"取消"后所有变更撤销

### ⑥ 验证方法

手动测试：
1. 打开弹窗 → 列表初始为空
2. 新增一对 → 列表显示
3. 取消勾选 → manager 中该 pair enabled=False
4. 删除一对 → 列表移除
5. 尝试加入 A 是 B 的子目录 → 报错

### ⑦ 风险与注意
- 弹窗是 modal（`grab_set()`），关闭前用户不能操作主程序
- 路径包含关系判断：用 `Path.resolve()` + `relative_to` 试探，能成功说明有包含
- 编辑后的路径变化要触发首次同步重新走流程
- 列表数据双向绑定：界面改了立即反映到内部 list，点确定时统一应用到 manager

---

## 步骤 3.6 — 首次同步策略弹窗

### ① 目标
新增 pair 后弹窗让用户选择 A→B / B→A / A∪B 三种策略之一。

### ② 前置依赖
3.5、2.9。

### ③ 产出物

`src/gui/dialogs.py`（part 2，扩展）：

```python
class InitialSyncDialog:
    def __init__(self, folder_a: Path, folder_b: Path): ...
    def show(self) -> str | None:
        """返回 'a_to_b' / 'b_to_a' / 'union' / None（取消）"""
```

### ④ 实现要点

**布局**：
```
┌────────────────────────────────────────────┐
│ 首次同步策略                            [×] │
├────────────────────────────────────────────┤
│ 检测到这是新配对的文件夹，请选择初始同步方式：│
│                                             │
│ A: D:\Work  (1234 文件，2.3 GB)             │
│ B: E:\Backup  (567 文件，1.1 GB)            │
│                                             │
│ ○ A → B    以 A 为准，B 变为 A 的镜像      │
│            （B 中多余的 567 文件将被删除）  │
│                                             │
│ ○ B → A    以 B 为准，A 变为 B 的镜像      │
│            （A 中多余的 1234 文件将被删除） │
│                                             │
│ ● A ∪ B    合集模式，互相补齐              │
│            （冲突以时间戳新的为准）         │
│                                             │
│              [开始同步]    [取消]           │
└────────────────────────────────────────────┘
```

**控件**：
- `ttk.Radiobutton` 三选一
- 头部显示两个文件夹的预扫描信息（文件数 + 总大小）
- "开始同步"按钮校验：A 模式下 B 多余文件数 > 100 时再次确认

**预扫描**：弹窗弹出前后台快速 `FolderScanner.scan_iter` 统计文件数和总大小，弹窗中显示。扫描期间按钮禁用，显示"正在统计..."

### ⑤ 验收标准
- [ ] 新增 pair 后自动弹出此弹窗
- [ ] 显示双方文件数和总大小
- [ ] 默认选中 A∪B 合集模式
- [ ] 选 A→B 模式且 B 多余文件超 100 时弹二次确认
- [ ] "开始同步"返回对应策略字符串，弹窗关闭
- [ ] "取消"返回 None，pair 不被添加（manager.add_pair 回滚）
- [ ] 关闭按钮（×）等同于取消

### ⑥ 验证方法

手动测试：
1. 准备 A 文件夹（10 文件）和 B 文件夹（5 文件，与 A 部分重复）
2. 通过 3.5 弹窗新增 pair
3. 出现首次同步弹窗，文件数显示正确
4. 选 A→B 模式，由于 B 多余文件不足 100 不弹二次确认，直接开始
5. 同步后 B 与 A 完全一致

### ⑦ 风险与注意
- 预扫描在 USB 慢盘上很慢，必须显示"统计中..."并允许用户跳过统计直接选模式
- A→B 模式会删除 B 端文件（虽然走回收站），文案要明显警示
- 弹窗取消后必须回滚 add_pair 的状态（pair 已加入但未启动 watcher）
- 大量文件首次同步是耗时操作，开始后弹窗应该关闭，进度在托盘 tooltip 体现

---

## 步骤 3.7 — 冲突选择弹窗

### ① 目标
用户选择冲突处理模式时，每次冲突弹窗让用户决定保留 A、B 或都保留。

### ② 前置依赖
3.5、2.6（ConflictResolver 的 ask_callback）。

### ③ 产出物

`src/gui/dialogs.py`（part 3，扩展）：

```python
class ConflictDialog:
    def __init__(self, conflict: ConflictInfo): ...
    def show(self) -> Resolution: ...
    
def make_conflict_callback() -> Callable[[ConflictInfo], Resolution]:
    """生成给 ConflictResolver 用的线程安全回调"""
```

### ④ 实现要点

**布局**：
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

**线程安全回调**：
- ConflictResolver 在 worker 线程中调用 ask_callback
- 但弹窗必须在 GUI 线程显示
- 实现：`make_conflict_callback` 用 `threading.Event` + `queue.Queue` 跨线程通信

```python
def make_conflict_callback():
    def callback(info: ConflictInfo) -> Resolution:
        result_q = queue.Queue(1)
        # 通过 GUI 主循环发起弹窗
        gui_root.after(0, lambda: _show_dialog_in_gui(info, result_q))
        try:
            return result_q.get(timeout=1800)  # 30 分钟超时
        except queue.Empty:
            return Resolution.SKIP
    return callback
```

**"应用相同选择"**：勾选后该次同步任务期间不再弹窗，全用上次选择

### ⑤ 验收标准
- [ ] 冲突策略设为"用户选择"时，每个冲突弹窗
- [ ] 弹窗显示文件路径、双方大小和修改时间
- [ ] 三按钮分别返回 KEEP_A/KEEP_B/KEEP_BOTH
- [ ] 关闭按钮返回 SKIP
- [ ] 勾选"应用相同选择"后，本次同步剩余冲突不再弹窗
- [ ] worker 线程调用 callback 不死锁
- [ ] 30 分钟无响应自动返回 SKIP（避免永久阻塞）

### ⑥ 验证方法

手动测试：
1. 配置冲突策略为"用户选择"
2. 在 A、B 两端同时修改同一文件
3. 等同步触发，弹窗出现
4. 选"保留 A" → A 端版本同步到 B
5. 制造多个冲突 → 勾选"应用相同选择" → 后续不再弹窗

### ⑦ 风险与注意
- worker 线程不能直接 `tk.Tk()`，必须通过 GUI 主循环（`after(0, ...)`）
- "对所有冲突应用"的状态应保存在 callback 闭包中，每次同步任务结束清空
- 多个冲突可能同时触发，弹窗要排队（用一个 Lock 保证同时只有一个弹窗）
- 用户长时间不响应时，业务日志要记 WARNING

---

## 步骤 3.8 — 排除规则编辑弹窗

### ① 目标
让用户编辑排除模式列表，所见即所得。

### ② 前置依赖
3.5、2.1（ExcludeFilter）。

### ③ 产出物

`src/gui/dialogs.py`（part 4，扩展）：

```python
class ExcludeRulesDialog:
    def __init__(self, config: Config, manager: SyncManager): ...
    def show(self) -> None: ...
```

### ④ 实现要点

**布局**：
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
│ │ *.镜合tmp                        │ │
│ └──────────────────────────────────┘ │
│ [+ 添加] [- 删除] [↺ 恢复默认]      │
│                                       │
│ 提示：以 / 结尾匹配目录，如           │
│       node_modules/                   │
│                       [确定] [取消]  │
└──────────────────────────────────────┘
```

**控件**：
- `tk.Listbox` 显示规则列表
- "添加"按钮 → `simpledialog.askstring` 输入新规则
- "删除"按钮 → 删除当前选中项
- "恢复默认"按钮 → 弹确认后恢复默认规则集
- 规则不允许为空、不允许重复

**确定时**：
- 更新 `config.exclude.patterns`
- 通知所有 watcher 的 ExcludeFilter `update_patterns`
- 立即生效，无需重启

**默认规则**：硬编码列表，包含所有 OS 临时文件 + 自身 `.镜合tmp`

### ⑤ 验收标准
- [ ] 弹窗显示当前所有排除规则
- [ ] 添加新规则后立即出现在列表
- [ ] 删除选中规则后立即从列表移除
- [ ] "恢复默认"覆盖当前规则为默认集
- [ ] 空规则被拒绝，提示"规则不能为空"
- [ ] 重复规则被拒绝，提示"规则已存在"
- [ ] 点确定后规则写入配置文件
- [ ] 新规则立即对所有 watcher 生效
- [ ] 必须包含 `*.镜合tmp`（不允许删除）

### ⑥ 验证方法

手动测试：
1. 打开弹窗，看到默认规则
2. 添加 `*.bak` 规则
3. 关闭弹窗，在 A 文件夹创建 `test.bak`
4. 等待 3 秒，B 文件夹**没有** `test.bak`（被排除）
5. 再次打开弹窗，删除 `*.bak`
6. 在 A 创建 `another.bak` → 这次同步过去

### ⑦ 风险与注意
- `*.镜合tmp` 是程序自己的临时文件后缀，删除会导致同步循环，必须强制保留
- 规则改变时 watcher 的内部缓存要清空（之前已排除的事件可能需要重新处理，但本项目接受次启动后再生效）
- 用户输入不合法 glob 模式（如带非法字符）时给出提示，不让保存
- 弹窗 modal，关闭前不能操作其他界面

---

## 阶段三完成标志

- [ ] 8 个步骤全部通过验收
- [ ] 手动测试覆盖所有界面操作
- [ ] 托盘图标常驻、菜单完整、双击悬浮窗动画流畅
- [ ] 4 类弹窗都能正确返回结果
- [ ] code-map.md 更新：界面层 5 个模块（tray、float_window、dialogs 4 部分）已记录
- [ ] **M2 里程碑达成**：纯界面操作即可完成所有用户场景，无需手改配置文件

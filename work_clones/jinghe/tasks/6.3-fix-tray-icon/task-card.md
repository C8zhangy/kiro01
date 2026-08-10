# 任务卡：6.3-fix 托盘图标不显示修复

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-20 09:29:25
> 任务卡版本：6.3-fix-v1
> 类型：紧急修复（打包后发现托盘图标不显示）

## 1. 任务范围

做：
- 修改 `src/gui/tray.py`：`run()` 消息循环改为 `PeekMessage` 标准消息分发
- 修改 `src/gui/tray.py`：`show()` 中 NIM_ADD 后追加 `NIM_SETVERSION` 调用
- 修改 `src/gui/tray.py`：`_load_icon` 图标尺寸改为系统 `SM_CXSMICON` 动态获取

不做：
- 不改 TrayApp / TrayIcon 的公共接口签名
- 不改 spec 打包配置
- 不改 main.py

## 2. 依赖检查

| 模块 | 接口 |
|------|------|
| src/gui/tray.py | `TrayIcon.show()` / `TrayIcon.run()` / `TrayIcon._load_icon()` — 均为内部修改 |

## 3. 接口契约

公共接口不变。仅内部实现修改：

```python
# --- 修改 1：删除顶部 ICON_SIZE 常量，_load_icon 动态获取尺寸 ---

def _load_icon(self, icon_path: Path) -> tuple[object, bool]:
    """加载 ICO 文件为 HICON。

    Args: icon_path: .ico 文件路径。
    Returns: (hicon, owns_hicon) 元组。
    """
    # 使用系统推荐的小图标尺寸（高 DPI 感知）
    cx = win32api.GetSystemMetrics(win32con.SM_CXSMICON)
    cy = win32api.GetSystemMetrics(win32con.SM_CYSMICON)
    ...


# --- 修改 2：show() 末尾追加 _set_version ---

def _set_version(self) -> None:
    """NIM_ADD 后设置通知图标版本（Windows Vista+ 要求）。

    Raises: 不抛异常，失败仅 warning 日志。
    """


# --- 修改 3：run() 改为标准消息循环 ---

def run(self) -> None:
    """进入消息循环，阻塞当前线程直到 stop()。

    Raises: RuntimeError: 未 show() 时调用。
    """
    # PeekMessage + TranslateMessage + DispatchMessage
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 消息循环方式 | PeekMessage + TranslateMessage + DispatchMessage | PumpWaitingMessages 是 COM 简化版，不保证分发所有窗口消息到 wndproc | PeekMessage hwnd 参数传 0（全线程消息），不传 self.hwnd（否则漏掉广播消息） |
| NIM_SETVERSION | NIM_ADD 后立即调用 | Win Vista+ 要求设置通知版本才能正确显示；不设置可能被系统隐藏到溢出区 | pywin32 的 Shell_NotifyIcon tuple 参数数量因版本不同；NIM_SETVERSION=4 是常量非枚举 |
| 图标尺寸 | SM_CXSMICON 动态获取 | 硬编码 16px 在高 DPI (125%/150%) 下可能加载失败或模糊 | GetSystemMetrics 返回值可能为 20/24/32，ICO 文件必须含对应尺寸否则 Windows 缩放 |
| PeekMessage 的 sleep | 0.02s (50fps) | 平衡 CPU 占用和响应速度 | 不能用 0（100% CPU）；不能太大（>0.1s 会延迟菜单响应） |

### 4.1 易错点详解

#### E1：PeekMessage 返回值

```python
# pywin32 的 PeekMessage 返回 tuple: (int, PyMSG)
# rc[0] 为 0 表示无消息，非零表示有消息
# rc[1] 是 MSG 结构体，传给 TranslateMessage/DispatchMessage
rc = win32gui.PeekMessage(None, 0, 0, win32con.PM_REMOVE)
if rc[0]:
    win32gui.TranslateMessage(rc[1])
    win32gui.DispatchMessage(rc[1])
```

注意：`PeekMessage` 第一个参数是 hwnd，传 `None`（即 0）接收当前线程所有消息。

#### E2：NIM_SETVERSION 的 NID 格式

```python
# Shell_NotifyIcon(NIM_SETVERSION, nid) 的 nid 最少需要：
# (hwnd, id, 0, 0, 0, "", "", 0, "", 0, uVersion)
# 但 pywin32 实际只需要前几个字段 + uVersion 在特定位置
# 安全做法：传完整 10 元素 tuple，uVersion 在第 11 位
NIM_SETVERSION = 4
NOTIFYICON_VERSION_4 = 4
```

如果 pywin32 版本不支持 NIM_SETVERSION 的 tuple 长度，降级为仅 warning 日志，不影响主流程。

#### E3：ICON_SIZE 引用清理

删除顶部 `ICON_SIZE: int = 16` 后，确认全文无其他引用该常量的地方。`_load_icon` 内部用局部变量 `cx`/`cy`。

## 5. 验收标准

- [ ] `ICON_SIZE` 顶部常量已删除
- [ ] `_load_icon` 使用 `GetSystemMetrics(SM_CXSMICON)` 和 `SM_CYSMICON` 获取尺寸
- [ ] `_load_icon` 的 `LoadImage` 调用使用动态 cx/cy
- [ ] `show()` 中 `NIM_ADD` 成功后调用 `self._set_version()`
- [ ] `_set_version()` 方法存在，调用 `Shell_NotifyIcon(4, nid)`
- [ ] `_set_version()` 异常时仅 warning 日志不抛出
- [ ] `run()` 不再使用 `PumpWaitingMessages()`
- [ ] `run()` 使用 `PeekMessage(None, 0, 0, PM_REMOVE)` 获取消息
- [ ] `run()` 有消息时调用 `TranslateMessage` + `DispatchMessage`
- [ ] `run()` 无消息时 sleep(0.02)
- [ ] `run()` 仍检查 `self._stop_flag`
- [ ] `run()` 仍在 `not self._shown` 时 raise RuntimeError
- [ ] 文件 ≤ 300 行，函数 ≤ 50 行
- [ ] 无裸 print
- [ ] 公共函数类型注解和 docstring 完整
- [ ] exe 打包后双击 → 系统托盘出现图标（3 秒内）
- [ ] 右键图标 → 弹出菜单
- [ ] 无 crash.log 新增内容

## 6. 测试要点

- _load_icon: mock GetSystemMetrics 返回 20 → LoadImage 被调用时 cx=20, cy=20
- _load_icon: LoadImage 失败 → fallback 到系统默认图标
- _set_version: mock Shell_NotifyIcon 成功 → 无异常
- _set_version: mock Shell_NotifyIcon 抛异常 → 仅 warning 日志，不传播
- show: 正常流程 → NIM_ADD 后调用 _set_version
- run: stop_flag 未 set → 循环执行 PeekMessage
- run: stop_flag set → 循环退出
- run: 未 show 时调用 → RuntimeError

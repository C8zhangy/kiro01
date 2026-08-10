# 任务卡：4.2 托盘气泡通知

> 规划者：planner-window (Kiro)
> 创建时间：2026-05-19 21:31:52
> 任务卡版本：4.2-v1
> 对应开发步骤：docs/dev-steps/04-stage4-system.md 步骤 4.2

## 1. 任务范围

做：
- 在 `src/gui/tray.py` 的 TrayIcon 类新增 `notify()` 方法
- 新增 `src/gui/notify_throttle.py`（节流器，独立文件）
- 新增 `tests/unit/test_notify_throttle.py` 单元测试
- 新增 `tests/manual/notify_smoke.py` 手动烟雾测试脚本

不做：
- 不修改 tray_app.py（集成到 tray_app 是后续步骤）
- 不实现触发逻辑（谁调 notify 由 4.3/5.x 决定）
- 不引入新依赖

## 2. 依赖检查

| 步骤 | 接口 | 确认 |
|------|------|------|
| 3.1 | `TrayIcon.show()` / `TrayIcon.hwnd` / `TrayIcon._hicon` / `TrayIcon._tooltip` | ✅ 已确认源码 |
| 3.3 | `TrayIcon.run()` 消息循环 | ✅ 已确认 |

## 3. 接口契约

### src/gui/notify_throttle.py

```python
"""通知节流器：相同消息在窗口期内只发一次。"""

from __future__ import annotations

import time
import threading


class NotifyThrottle:
    """基于 key 的时间窗口节流器。

    Args: window_seconds: 同一 key 的最小间隔秒数。
    """

    def __init__(self, window_seconds: int = 60) -> None: ...

    def should_send(self, key: str) -> bool:
        """判断 key 是否可以发送。

        Args: key: 节流标识（通常是 title+message 的组合）。
        Returns: True 可发送，False 被节流。
        """

    def reset(self, key: str | None = None) -> None:
        """重置节流状态。

        Args: key: 指定 key 重置；None 则全部重置。
        """
```

### src/gui/tray.py 新增方法

```python
class TrayIcon:
    # ... 已有方法不动 ...

    def notify(
        self,
        title: str,
        message: str,
        icon_type: str = "info",
        timeout_seconds: int = 5,
    ) -> bool:
        """显示系统托盘气泡通知。

        Args:
            title: 通知标题（≤63 字符）。
            message: 通知正文（≤255 字符）。
            icon_type: 图标类型 'info' | 'warning' | 'error'。
            timeout_seconds: 超时秒数（Windows 10+ 已忽略但仍需传）。
        Returns: True 已发送，False 被节流或未 show。
        Raises: ValueError: icon_type 不合法时。
        """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 节流器独立文件 | notify_throttle.py | 单一职责、可独立测试 | — |
| 节流 key | `f"{title}|{message}"` | 标题+内容一致才节流 | 不要只用 title（不同 message 会被误吞） |
| NID 元组 flags | 加 `NIF_INFO` | 必须加此 flag 才能显示气泡 | W1：NID 元组顺序必须正确 |
| message 截断 | `message[:255]` | Windows 限 256 字符（含 \0） | 不截断会静默失败 |
| title 截断 | `title[:63]` | Windows 限 64 字符（含 \0） | 同上 |
| icon_type 映射 | dict → NIIF_INFO/WARNING/ERROR | 清晰映射 | 无效 type 给 ValueError 不给默认值 |
| 线程安全 | 节流器内部加 Lock | notify 可能从多线程调用 | G2：用 threading.Lock |
| 未 show 时调用 | 返回 False 记日志 | 不抛异常，防御式 | — |

## 4.1 易错点详解

### W1：Shell_NotifyIcon NID 元组顺序（气泡通知版）

```python
# 气泡通知需要 10 元素的 NID 元组：
ICON_TYPE_MAP: dict[str, int] = {
    "info": win32gui.NIIF_INFO,
    "warning": win32gui.NIIF_WARNING,
    "error": win32gui.NIIF_ERROR,
}

def notify(self, title, message, icon_type="info", timeout_seconds=5):
    if not self._shown:
        self._log.warning("托盘未显示，跳过通知")
        return False
    if icon_type not in ICON_TYPE_MAP:
        raise ValueError(f"icon_type 必须是 info/warning/error，收到: {icon_type!r}")

    flags = (win32gui.NIF_ICON | win32gui.NIF_MESSAGE
             | win32gui.NIF_TIP | win32gui.NIF_INFO)
    nid = (
        self.hwnd,                                    # hwnd
        self.NID_ID,                                  # uID
        flags,                                        # uFlags
        WM_TRAY,                                      # uCallbackMessage
        self._hicon,                                  # hIcon
        self._tooltip,                                # szTip
        message[:255],                                # szInfo（气泡正文）
        timeout_seconds * 1000,                       # uTimeout
        title[:63],                                   # szInfoTitle（气泡标题）
        ICON_TYPE_MAP[icon_type],                     # dwInfoFlags
    )
    win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid)
    return True
```

关键点：
- NID 必须是 **10 个元素** 的元组（带气泡字段比普通 6 元素多 4 个）
- 顺序：hwnd → uID → flags → msg → hIcon → tip → **info → timeout → infoTitle → infoFlags**
- flags 必须包含 `NIF_INFO`，否则气泡字段被忽略
- `NID_ID` 必须与 show 时注册的一致（本项目固定为 1）

### G1：异常处理 — notify 不能崩溃调用者

```python
def notify(self, title, message, icon_type="info", timeout_seconds=5):
    # ... 参数校验 ...
    try:
        win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid)
    except Exception as e:
        self._log.exception("发送气泡通知失败：%s", e)
        return False
    self._log.debug("气泡通知已发送：%s - %s", title, message[:50])
    return True
```

关键点：
- Shell_NotifyIcon 可能因系统原因失败（如窗口已销毁）
- 通知是非关键操作，失败不应崩溃主流程
- catch 后记 exception 级日志，返回 False

### G2：线程安全 — 节流器

```python
class NotifyThrottle:
    def __init__(self, window_seconds: int = 60) -> None:
        self._window = window_seconds
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def should_send(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            last = self._last.get(key, 0.0)
            if now - last < self._window:
                return False
            self._last[key] = now
            return True
```

关键点：
- `_last` 字典在多线程下必须用 Lock 保护
- check-and-set 必须在同一个 with lock 块内（原子操作）
- 不要用 RLock（没有递归需求，Lock 更轻量）

### G3：资源生命周期 — 节流器 reset

```python
def reset(self, key: str | None = None) -> None:
    with self._lock:
        if key is None:
            self._last.clear()
        else:
            self._last.pop(key, None)
```

关键点：
- reset 也需要加锁
- `pop(key, None)` 不抛 KeyError

### W1 补充：notify 与已有 _notify 的关系

```python
# 注意：已有 _notify() 是私有方法（6 元素 NID，不含气泡）
# 新的 notify() 是公共方法（10 元素 NID，含气泡）
# 两者独立，不要复用 _notify 内部实现
```

## 5. 验收标准

- [ ] `src/gui/notify_throttle.py` 存在，含 NotifyThrottle 类
- [ ] NotifyThrottle.__init__ 接受 window_seconds 参数
- [ ] NotifyThrottle.should_send 首次调用返回 True
- [ ] NotifyThrottle.should_send 窗口期内重复调用返回 False
- [ ] NotifyThrottle.should_send 窗口期后调用返回 True
- [ ] NotifyThrottle.reset(key) 重置指定 key
- [ ] NotifyThrottle.reset(None) 重置全部
- [ ] NotifyThrottle 内部有 threading.Lock 保护
- [ ] TrayIcon.notify() 方法存在，签名与契约一致
- [ ] notify() 返回 True 当正常发送
- [ ] notify() 未 show 时返回 False 不抛异常
- [ ] notify() icon_type 非法时抛 ValueError
- [ ] notify() message 超 255 字符自动截断不报错
- [ ] notify() title 超 63 字符自动截断不报错
- [ ] notify() 内部集成节流器，60 秒内同 key 返回 False
- [ ] notify() Shell_NotifyIcon 失败时 catch + 日志 + 返回 False
- [ ] NID 元组 10 个元素，顺序正确
- [ ] 无裸 print，日志走 get_app_logger
- [ ] 所有公共函数有类型注解 + docstring
- [ ] notify_throttle.py ≤ 300 行，函数 ≤ 50 行
- [ ] tray.py 新增后仍 ≤ 300 行
- [ ] pytest tests/unit/test_notify_throttle.py -v 全绿
- [ ] tests/manual/notify_smoke.py 存在且可运行

## 6. 测试要点

- should_send: 首次调用 → True
- should_send: 立即重复 → False
- should_send: 不同 key → 各自独立，互不影响
- should_send: 模拟时间流逝超窗口期 → True
- reset: 指定 key → 该 key 下次可发送
- reset: None → 全部 key 下次可发送
- notify: 未 show → False
- notify: icon_type="invalid" → ValueError
- notify: message 300 字符 → 不报错（截断）
- notify: title 100 字符 → 不报错（截断）
- notify: 正常调用（mock Shell_NotifyIcon）→ True
- notify: Shell_NotifyIcon 抛异常 → False + 日志
- notify: 60 秒内重复同 title+message → False（节流）

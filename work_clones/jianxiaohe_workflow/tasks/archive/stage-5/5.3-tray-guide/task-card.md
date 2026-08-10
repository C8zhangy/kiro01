# 任务卡：5.3-tray-guide 系统托盘与首启引导
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 05:47:07 | 版本：5.3-tray-guide-v1
> 对应：docs/dev-steps 步骤 5.3

---

## 1. 任务范围

**做什么**：
- 实现 `src/ui/tray_icon.py`：pystray 系统托盘，Idle/Running 双态图标，全中文菜单（显示主窗口/退出）
- 实现首次启动引导弹窗：检测 `app_meta` 表 `first_run_done` 标记，首次弹出操作流程说明
- 图标资源准备（Pillow 动态生成或静态 PNG）

**不做什么**：
- 不涉及主窗口内部逻辑改动
- 不涉及任务执行状态管理（仅接收状态切换信号）
- 不修改数据库 schema（app_meta 表已由 1.3 建立）

---

## 2. 依赖检查

| 依赖步骤 | 提供内容 | 接口/表 |
|-----------|----------|---------|
| 1.3 sqlite_schema | `app_meta` 表（key TEXT PK, value TEXT） | INSERT/SELECT on app_meta |
| 5.1 main_window | MainWindow 实例，`show()`/`hide()` 方法 | `MainWindow.show()`, `MainWindow.hide()` |

---

## 3. 接口契约

```python
# src/ui/tray_icon.py

from enum import Enum
from typing import Callable
import pystray
from PIL import Image


class TrayState(Enum):
    """托盘图标状态。"""
    IDLE = "idle"
    RUNNING = "running"


class TrayIcon:
    """系统托盘图标管理器。"""

    def __init__(self, on_show: Callable[[], None], on_quit: Callable[[], None]) -> None:
        """
        初始化托盘图标。
        :param on_show: "显示主窗口"回调
        :param on_quit: "退出"回调
        """
        ...

    def start(self) -> None:
        """启动托盘图标（非阻塞，内部起线程）。"""
        ...

    def set_state(self, state: TrayState) -> None:
        """切换 Idle/Running 图标状态。"""
        ...

    def stop(self) -> None:
        """移除托盘图标并释放资源。"""
        ...


def _create_icon_image(state: TrayState) -> Image.Image:
    """用 Pillow 生成对应状态的 16x16 图标。"""
    ...


# src/ui/first_run_guide.py

import sqlite3


def check_first_run(conn: sqlite3.Connection) -> bool:
    """检查是否首次启动（app_meta 无 first_run_done 记录）。"""
    ...


def mark_first_run_done(conn: sqlite3.Connection) -> None:
    """写入 first_run_done=1 到 app_meta。"""
    ...


def show_guide_dialog(parent) -> None:
    """显示首次启动引导弹窗（模态，tkinter messagebox 或 Toplevel）。"""
    ...
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 图标生成方式 | Pillow 动态绘制 | 无需打包静态资源，颜色可配 | 需确保 16x16 在高 DPI 下清晰 |
| 托盘线程模型 | pystray 内置线程 | pystray.Icon.run_detached() 非阻塞 | 回调需 thread-safe 回到主线程 |
| 引导弹窗实现 | tkinter Toplevel 模态窗 | 与主窗口同框架，无额外依赖 | 必须 grab_set 确保模态 |
| 首启检测时机 | 主窗口 show 后立即检测 | 确保主窗口已就绪再弹窗 | conn 需从调用方传入，不自行打开 |

---

## 5. 验收标准

- [ ] 应用启动后系统托盘出现图标
- [ ] 托盘图标默认 Idle 状态外观（绿色圆点）
- [ ] 调用 `set_state(TrayState.RUNNING)` 后图标变为 Running 外观（橙色圆点）
- [ ] 右键托盘菜单显示"显示主窗口"和"退出"两项，全中文
- [ ] 点击"显示主窗口"触发 on_show 回调
- [ ] 点击"退出"触发 on_quit 回调
- [ ] 首次启动（app_meta 无记录）弹出引导弹窗
- [ ] 引导弹窗关闭后写入 `first_run_done` 标记
- [ ] 后续启动不再弹出引导弹窗
- [ ] `stop()` 后托盘图标从系统托盘消失
- [ ] 托盘回调在 tkinter 主线程执行，无线程安全问题

---

## 6. 测试要点

- TrayIcon 初始化后 start/stop 生命周期正常
- set_state 在两种状态间切换，图标对象更新
- check_first_run 空表返回 True
- check_first_run 有记录返回 False
- mark_first_run_done 写入后 check_first_run 返回 False
- on_show/on_quit 回调被正确触发
- 主窗口最小化后托盘图标仍可见（手动验证）
- 高 DPI 显示器下图标无模糊（手动验证）

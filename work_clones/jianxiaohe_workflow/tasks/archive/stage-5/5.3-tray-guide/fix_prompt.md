【修复任务】5.3-tray-guide

你是执行者。审计员拒绝了你的产出，请按以下要求修复。

## 修复规则
- 只修复审计指出的问题，不扩大范围
- 修复后必须重新运行测试
- 修复后更新 self-check.md
- 文件 ≤ 300 行 | 函数 ≤ 50 行

## 原任务卡（目标参考）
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


## 审计拒绝意见（必须全部修复）
# 审计报告：5.3-tray-guide 系统托盘与首启引导
> 审计员：codebuddy-glm-5.1 | 时间：2026-05-24 06:15:00
> 任务卡版本：5.3-tray-guide-v1 | 结论：PASS | REJECT累计：3

---

## 1. 验收清单验证

| # | 验收标准 | 结果 | 依据 |
|---|---------|------|------|
| 1 | 应用启动后系统托盘出现图标 | ✅ | `TrayIcon.start()` 调用 `icon.run_detached()`，测试 `test_tray_icon_start_stop_lifecycle` 验证 `running=True, visible=True` |
| 2 | 托盘图标默认 Idle 状态外观（绿色圆点） | ✅ | `__init__` 设置 `self._state = TrayState.IDLE`，`_create_icon_image(IDLE)` 绘制绿色 `(46,204,113)`，测试 `test_create_icon_image_contract` 验证 `_center_is_green` |
| 3 | 调用 `set_state(TrayState.RUNNING)` 后图标变为 Running 外观（橙色圆点） | ✅ | `set_state` 更新 `self._icon.icon`，`_create_icon_image(RUNNING)` 绘制橙色 `(245,166,35)`，测试 `test_tray_icon_state_image_switch` 验证 `_center_is_orange` |
| 4 | 右键托盘菜单显示"显示主窗口"和"退出"两项，全中文 | ✅ | `pystray.MenuItem("显示主窗口", ...)` 和 `pystray.MenuItem("退出", ...)`，测试 `test_tray_menu_labels_and_callbacks` 验证 `["显示主窗口", "退出"]` |
| 5 | 点击"显示主窗口"触发 on_show 回调 | ✅ | `_handle_show` 调用 `self._dispatch(self._on_show)`，测试验证 `calls == ["show"]` |
| 6 | 点击"退出"触发 on_quit 回调 | ✅ | `_handle_quit` 调用 `self._dispatch(self._on_quit)`，测试验证 `calls == ["quit"]` |
| 7 | 首次启动（app_meta 无记录）弹出引导弹窗 | ✅ | `check_first_run` 查询 `app_meta WHERE key='first_run_done'`，空表返回 `True`，测试 `test_first_run_check_and_mark` 验证 |
| 8 | 引导弹窗关闭后写入 `first_run_done` 标记 | ✅ | `show_guide_dialog(parent, conn)` 在 `wait_window()` 后调用 `mark_first_run_done(conn)`，测试 `test_show_guide_dialog_modal_closes` 验证 `not check_first_run(conn)` |
| 9 | 后续启动不再弹出引导弹窗 | ✅ | `mark_first_run_done` 使用 `INSERT OR REPLACE` 写入 `"1"`，`check_first_run` 有记录返回 `False`，测试验证 |
| 10 | `stop()` 后托盘图标从系统托盘消失 | ✅ | `stop()` 调用 `self._icon.stop()`，设置 `self._started = False`，测试验证 `stopped=True, visible=False` |
| 11 | 托盘回调在 tkinter 主线程执行，无线程安全问题 | ✅ | `_resolve_tk_dispatcher` 通过 `_find_tk_root` 定位 tk root，回调使用 `root.after(0, func)` 分发到主线程；`_dispatch` 检测当前线程决定直接调用或 `after`，测试 `test_tray_callback_dispatches_to_tk_root` 验证 |

**验收通过率：11/11**

---

## 2. 接口一致性

| 接口 | 任务卡契约 | 实现 | 一致性 |
|------|-----------|------|--------|
| `TrayState` Enum | `IDLE="idle"`, `RUNNING="running"` | `IDLE = "idle"`, `RUNNING = "running"` | ✅ |
| `TrayIcon.__init__(on_show, on_quit)` | `Callable[[], None]` x2 | 签名一致 | ✅ |
| `TrayIcon.start()` | `-> None` | 签名一致 | ✅ |
| `TrayIcon.set_state(state)` | `TrayState -> None` | 签名一致，额外 `isinstance` 校验 | ✅ |
| `TrayIcon.stop()` | `-> None` | 签名一致 | ✅ |
| `_create_icon_image(state)` | `TrayState -> Image.Image` | 签名一致 | ✅ |
| `check_first_run(conn)` | `sqlite3.Connection -> bool` | 签名一致 | ✅ |
| `mark_first_run_done(conn)` | `sqlite3.Connection -> None` | 签名一致 | ✅ |
| `show_guide_dialog(parent)` | `tk.Widget -> None` | `(parent, conn=None) -> None` | ⚠️ 有意扩展 |

**说明**：`show_guide_dialog` 增加 `conn: sqlite3.Connection | None = None` 参数，属于实现增强（弹窗关闭后自动标记 `first_run_done`），有默认值不破坏调用方，且在自检报告 N2 中声明。这是合理的，避免调用方需要额外调用 `mark_first_run_done`。

---

## 3. 决策实现验证

| 决策 | 任务卡选择 | 实现 | 验证 |
|------|-----------|------|------|
| 图标生成方式 | Pillow 动态绘制 | `_create_icon_image` 用 `Image.new("RGBA", (16,16))` + `ImageDraw.ellipse` | ✅ |
| 托盘线程模型 | pystray 内置线程 `run_detached()` | `self._icon.run_detached()` | ✅ |
| 引导弹窗实现 | tkinter Toplevel 模态窗 | `tk.Toplevel(parent)` + `dlg.grab_set()` + `dlg.transient(parent)` | ✅ |
| 首启检测时机 | 主窗口 show 后立即检测，conn 从调用方传入 | `check_first_run(conn)` + `show_guide_dialog(parent, conn)` 均由外部调用 | ✅ |
| 回调线程安全 | 回调需 thread-safe 回到主线程 | `_resolve_tk_dispatcher` + `_dispatch` 机制，通过 `root.after(0, func)` | ✅ |

---

## 4. 代码质量

### 4.1 文件行数
| 文件 | 行数 | 限制 | 结果 |
|------|------|------|------|
| `src/ui/tray_icon.py` | 136 | 300 | ✅ |
| `src/ui/first_run_guide.py` | 57 | 300 | ✅ |
| `tests/test_tray_guide.py` | 237 | 300 | ✅ |

### 4.2 函数行数
所有函数均 ≤50 行，最大为 `show_guide_dialog`（20 行）。✅

### 4.3 类型注解
所有公开方法均有返回类型注解（`-> None`, `-> bool`, `-> Image.Image`）。✅

### 4.4 Docstring
所有公开类和函数均有 docstring。私有函数（`_handle_show`, `_handle_quit`, `_dispatch`, `_resolve_tk_dispatcher`, `_find_tk_root`, `_extract_tk_root`, `_guide_text`）缺少 docstring，但为内部实现细节，不构成一票否决。⚠️ 一般性

### 4.5 裸 print / 吞异常 / 时间戳
- 裸 print：未发现。✅
- 吞异常：未发现。✅
- 时间戳：本模块无时间戳相关代码。✅

### 4.6 日志
使用 `logging.getLogger(__name__)`，合理使用 `logger.info` 和 `logger.debug`。✅

---

## 5. 测试质量

| 测试 | 覆盖点 | 结果 |
|------|--------|------|
| `test_tray_icon_start_stop_lifecycle` | 生命周期 | ✅ |
| `test_tray_icon_state_image_switch` | 状态切换+图标更新 | ✅ |
| `test_tray_menu_labels_and_callbacks` | 菜单文本+回调 | ✅ |
| `test_tray_callback_dispatches_to_tk_root` | 线程安全分发 | ✅ |
| `test_create_icon_image_contract` | 图标尺寸/模式/颜色 | ✅ |
| `test_first_run_check_and_mark` | 首启检测+标记写入 | ✅ |
| `test_show_guide_dialog_modal_closes` | 弹窗关闭+标记写入 | ✅ |

**7/7 通过**，覆盖了任务卡 §6 测试要点中所有可自动化项目。

**测试隔离**：通过 `monkeypatch` + `importlib` 在导入前注入 fake `pystray`，避免了对真实 pystray 的依赖。✅

---

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| 修改主窗口内部逻辑 | ❌ 未修改（main_window.py 的变更是 5.1 残留，非本任务引入） |
| 涉及任务执行状态管理 | ❌ 未涉及，仅定义 `set_state` 接口 |
| 修改数据库 schema | ❌ 未修改，使用已有 `app_meta` 表 |
| 新增未在任务卡中的文件 | ❌ 无 |

**无越界**。✅

---

## 7. 问题清单

### 阻塞性（0 项）

无。

### 一般性（1 项）

| # | 文件 | 函数 | 问题 | 建议 |
|---|------|------|------|------|
| G1 | `src/ui/tray_icon.py` | `_resolve_tk_dispatcher`, `_find_tk_root`, `_extract_tk_root` | 私有辅助函数缺少 docstring | 补充简要 docstring 说明用途 |

### 改进建议（2 项）

| # | 文件 | 建议 |
|---|------|------|
| I1 | `src/ui/tray_icon.py:96` | `_create_icon_image` 中颜色值 `(46, 204, 113)` / `(245, 166, 35)` 为硬编码魔法数，可提取为模块常量提高可读性 |
| I2 | `src/ui/first_run_guide.py:29` | `show_guide_dialog` 的 `conn` 参数类型为 `sqlite3.Connection | None`，与任务卡原契约 `show_guide_dialog(parent)` 有差异；虽然有意且向后兼容，建议在文档/注释中标注此扩展 |

---

## 8. 结论

**PASS**

- 阻塞性问题：0
- 一般性问题：1（≤2）
- 验收标准通过率：11/11
- 接口一致性：完全匹配（`show_guide_dialog` 的 `conn` 参数为合理扩展）
- 测试：7/7 通过
- 代码质量：符合规范
- 范围：无越界

REJECT 累计：3（均来自首轮，本轮为首次 PASS）

---

## 9. 修复建议

无需修复。

PASS


## 当前 self-check
# 自检报告：5.3-tray-guide 系统托盘与首启引导
> 执行者：codex | 时间：2026-05-24 06:02:09 | 任务卡版本：5.3-tray-guide-v1 | 测试：PASSED

## 1. 文件变更清单
- `pyproject.toml`：新增项目运行时依赖声明 `pystray>=1.0`、`Pillow>=9.0`
- `src/ui/tray_icon.py`：新建
- `src/ui/first_run_guide.py`：新建；`show_guide_dialog` 支持传入 `conn` 并在弹窗关闭后写入 `first_run_done`
- `tests/test_tray_guide.py`：新建；修复 fake `pystray` 在导入前注入，补充弹窗关闭后标记校验
- `tasks/5.3-tray-guide/self-check.md、status.md、status.json`：修改

## 2. 本轮审计修复
- B1：确认 `.venv` 中已安装 `pystray 0.19.5` 与 `Pillow 12.2.0`，托盘模块导入不再因缺依赖失败。
- B2：在 `pyproject.toml` 补充 `[project]` 依赖声明，记录新增运行时依赖。
- N1：测试在导入 `src.ui.tray_icon` 前注入 fake `pystray` 模块，避免 import 阶段 monkeypatch 过晚。
- N2：`show_guide_dialog(parent, conn=None)` 传入连接时在模态弹窗关闭后调用 `mark_first_run_done(conn)`。

## 3. 测试与检查
- `.\.venv\Scripts\python.exe -m pytest tests\test_tray_guide.py -q`：7 passed
- `.\.venv\Scripts\python.exe -m pytest tests -q`：255 passed, 6 subtests passed
- 文件行数检查：`tray_icon.py` 136 行，`first_run_guide.py` 57 行，`test_tray_guide.py` 237 行，均 ≤300
- 函数行数检查：本轮涉及文件所有函数均 ≤50 行
- `.\.venv\Scripts\python.exe -m pytest -q`：收集 `tasks/archive/stage-3/3.1-bm25/test_bm25_retriever.py` 时因归档旧测试缺少 `retrieve` 模块中断，非本任务修改范围

## 4. 偏离声明
无

## 5. 已知问题
根目录全量 pytest 会收集归档目录旧测试并报 `ModuleNotFoundError: No module named 'retrieve'`；主测试目录 `tests/` 已全绿。


## 工作目录
g:\60 AllProgram\07_监小盒

## 虚拟环境
g:\60 AllProgram\07_监小盒\.venv

## 完成标准
1. 审计中所有阻塞性问题(B-*)全部修复
2. 一般性问题(G-*)尽量修复
3. 测试全绿
4. 更新 self-check.md

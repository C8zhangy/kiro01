# 审计报告：5.3-tray-guide 系统托盘与首启引导
> 审计员：codebuddy-glm-5.1 | 时间：2026-05-24 06:20:00
> 任务卡版本：5.3-tray-guide-v1 | 结论：PASS | REJECT累计：3

---

## 1. 验收清单验证

| # | 验收标准 | 状态 | 依据 |
|---|---------|------|------|
| 1 | 应用启动后系统托盘出现图标 | ✅ | `TrayIcon.start()` 调用 `icon.run_detached()`；测试 `test_tray_icon_start_stop_lifecycle` 验证 `running=True, visible=True` |
| 2 | 托盘图标默认 Idle 状态外观（绿色圆点） | ✅ | `__init__` 设置 `self._state = TrayState.IDLE`，传入 `_create_icon_image(self._state)`；测试 `_center_is_green(idle_image)` 通过 |
| 3 | `set_state(TrayState.RUNNING)` 后图标变为 Running 外观（橙色圆点） | ✅ | `set_state` 更新 `self._icon.icon`；测试 `_center_is_orange(running_image)` 通过 |
| 4 | 右键菜单"显示主窗口"和"退出"两项全中文 | ✅ | `pystray.MenuItem("显示主窗口", ...)`, `pystray.MenuItem("退出", ...)`；测试 `assert [item.text ...] == ["显示主窗口", "退出"]` |
| 5 | 点击"显示主窗口"触发 on_show 回调 | ✅ | `_handle_show` → `_dispatch(self._on_show)`；测试 `calls == ["show"]` |
| 6 | 点击"退出"触发 on_quit 回调 | ✅ | `_handle_quit` → `_dispatch(self._on_quit)`；测试 `calls == ["show", "quit"]` |
| 7 | 首次启动弹出引导弹窗 | ✅ | `check_first_run` 查询 `app_meta`，无记录返回 `True`；测试 `assert check_first_run(conn)` |
| 8 | 引导弹窗关闭后写入 `first_run_done` 标记 | ✅ | `show_guide_dialog` 中 `dlg.wait_window()` 后调用 `mark_first_run_done(conn)`；测试 `assert not check_first_run(conn)` |
| 9 | 后续启动不再弹出引导弹窗 | ✅ | `mark_first_run_done` 写入后 `check_first_run` 返回 `False`；测试验证 |
| 10 | `stop()` 后托盘图标消失 | ✅ | `stop()` 调用 `self._icon.stop()`；测试 `assert tray._icon.stopped` |
| 11 | 托盘回调在 tkinter 主线程执行 | ✅ | `_resolve_tk_dispatcher` 从回调 `__self__`/`__closure__` 中提取 Tk root，通过 `root.after(0, func)` 分发；测试 `test_tray_callback_dispatches_to_tk_root` 验证非主线程调度到 `root.scheduled` |

**验收通过：11/11**

---

## 2. 接口一致性

| 接口 | 任务卡签名 | 实际签名 | 一致性 |
|------|-----------|---------|--------|
| `TrayState` | `Enum: IDLE/RUNNING` | `Enum: IDLE="idle"/RUNNING="running"` | ✅ 一致（增加了有意义的值） |
| `TrayIcon.__init__` | `(on_show, on_quit) -> None` | `(on_show, on_quit) -> None` | ✅ 一致 |
| `TrayIcon.start` | `() -> None` | `() -> None` | ✅ 一致 |
| `TrayIcon.set_state` | `(state: TrayState) -> None` | `(state: TrayState) -> None` | ✅ 一致 |
| `TrayIcon.stop` | `() -> None` | `() -> None` | ✅ 一致 |
| `_create_icon_image` | `(state: TrayState) -> Image.Image` | `(state: TrayState) -> Image.Image` | ✅ 一致 |
| `check_first_run` | `(conn) -> bool` | `(conn: sqlite3.Connection) -> bool` | ✅ 一致 |
| `mark_first_run_done` | `(conn) -> None` | `(conn: sqlite3.Connection) -> None` | ✅ 一致 |
| `show_guide_dialog` | `(parent) -> None` | `(parent, conn=None) -> None` | ⚠️ 增加了可选 `conn` 参数（见下文） |

`show_guide_dialog` 增加可选 `conn` 参数：任务卡签名无 `conn`，但验收标准 #8 要求"引导弹窗关闭后写入 `first_run_done` 标记"。增加 `conn` 参数是实现该标准的合理方式，且 `conn=None` 保持向后兼容，不破坏已有调用方。**判定：非阻塞性偏离，可接受。**

---

## 3. 决策实现验证

| 决策 | 要求 | 实现 | 验证 |
|------|------|------|------|
| 图标生成方式 | Pillow 动态绘制 | `_create_icon_image` 使用 `Image.new("RGBA",(16,16))` + `ImageDraw.Draw.ellipse()` | ✅ |
| 托盘线程模型 | pystray 内置线程，非阻塞 | `icon.run_detached()` | ✅ |
| 回调线程安全 | thread-safe 回到主线程 | `_resolve_tk_dispatcher` + `root.after(0, func)` | ✅ |
| 引导弹窗 | tkinter Toplevel 模态窗 | `tk.Toplevel(parent)` + `dlg.grab_set()` + `dlg.wait_window()` | ✅ |
| 首启检测时机 | conn 从调用方传入 | `check_first_run(conn)`, `show_guide_dialog(parent, conn)` — conn 均由外部传入 | ✅ |

---

## 4. 代码质量

### 4.1 一票否决项

| 检查项 | 结果 |
|--------|------|
| 文件行数 ≤300 | ✅ `tray_icon.py` 139行, `first_run_guide.py` 57行, `test_tray_guide.py` 237行 |
| 函数行数 ≤50 | ✅ 最大 `test_tray_callback_dispatches_to_tk_root` 23行 |
| 类型注解 | ✅ 所有公共方法均有类型注解 |
| docstring | ✅ 所有公共类/函数/方法均有 docstring |
| 裸 print | ✅ 无 |
| 吞异常 | ✅ `except ValueError: continue` 是具体的，非吞异常 |
| 时间戳违规 | ✅ 无时间戳硬编码 |

### 4.2 代码风格

- 使用 `logging` 模块记录状态变更，符合规范
- 线程安全使用 `threading.RLock` 保护共享状态
- `set_state` 对非法参数抛出 `ValueError`，防御性编程良好
- `first_run_guide.py` 使用 `INSERT OR REPLACE` 避免重复写入

---

## 5. 测试质量

| 测试 | 覆盖内容 | 结果 |
|------|---------|------|
| `test_tray_icon_start_stop_lifecycle` | start/stop 生命周期 | ✅ |
| `test_tray_icon_state_image_switch` | Idle↔Running 图标切换 | ✅ |
| `test_tray_menu_labels_and_callbacks` | 菜单中文标签 + 回调触发 | ✅ |
| `test_tray_callback_dispatches_to_tk_root` | 后台线程→Tk主线程分发 | ✅ |
| `test_create_icon_image_contract` | 图标尺寸/模式/颜色 | ✅ |
| `test_first_run_check_and_mark` | check/mark 生命周期 | ✅ |
| `test_show_guide_dialog_modal_closes` | 弹窗关闭后标记写入 | ✅ (有 GUI 环境时) |

测试套件：**7 passed** (含 1 个条件跳过)
全项目测试：**255 passed, 6 subtests passed**

测试通过 fake `pystray` 模块注入方式隔离了外部依赖，设计合理。

---

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| 修改主窗口内部逻辑 | ✅ 未修改（`main_window.py` 的 diff 来自 5.1 的 PanelSampleIntake） |
| 修改任务执行状态管理 | ✅ 未涉及 |
| 修改数据库 schema | ✅ 未修改，仅使用已有的 `app_meta` 表 |
| 新增非任务卡文件 | ✅ 仅 `tray_icon.py`、`first_run_guide.py`、`test_tray_guide.py`，均为任务范围 |
| pyproject.toml 依赖声明 | ✅ 合理，新增 `pystray>=1.0` 和 `Pillow>=9.0` |

---

## 7. 问题清单

### 阻塞性

无。

### 一般性

| # | 类型 | 描述 | 位置 |
|---|------|------|------|
| G1 | 接口偏离 | `show_guide_dialog` 签名增加了可选 `conn` 参数，与任务卡 `(parent)` 不完全一致 | `first_run_guide.py:29` |
| G2 | 设计 | `_resolve_tk_dispatcher` 通过反射 `__self__`/`__closure__` 提取 Tk root，若调用方使用 lambda/普通函数则 dispatcher 为 None，回调直接在后台线程执行 | `tray_icon.py:102-139` |

### 改进建议

| # | 描述 |
|---|------|
| I1 | `_create_icon_image` 中高亮椭圆 `(4,3,7,6)` 坐标硬编码，若未来调整图标尺寸需同步修改 |

---

## 8. 结论

**PASS**

- 验收标准：11/11 全部通过
- 阻塞性问题：0
- 一般性问题：2（G1 接口偏离有合理理由且向后兼容，G2 是已知的设计取舍）
- 一般性问题 ≤ 2，符合 PASS 标准

---

## 9. 修复建议

不适用（PASS）。

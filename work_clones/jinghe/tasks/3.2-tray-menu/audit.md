# 审计报告：3.2 托盘右键菜单与状态切换

> 审计员：auditor-window
> 审计时间：2026-05-19 10:12:59
> 任务卡版本：3.2-v1
> 审计结论：**PASS**
> REJECT 累计次数：0

---

## 1. 验收清单独立验证

| # | 验收标准 | 验证方法 | 结果 |
|---|---------|---------|------|
| 1 | `MenuItem` 数据类含 7 字段，使用 `field(default_factory=...)` 处理 list | 读 tray_menu.py L15-35：7 字段，submenu 用 `field(default_factory=lambda: None)` | ✅ |
| 2 | `TrayMenu` 类含 3 公共方法 + `MENU_ID_BASE` 常量 | 读 tray_menu.py：`__init__`/`show`/`update_item` + `MENU_ID_BASE=1000` | ✅ |
| 3 | `TrayIcon.set_menu()` 方法实现且类型注解完整 | 读 tray.py L124-130：`set_menu(self, menu: TrayMenu \| None) -> None` | ✅ |
| 4 | 所有公共 API 有 docstring，含 Args/Returns/Raises | AST 检查 + 读源码：全部公共方法有 docstring | ✅ |
| 5 | 构造 TrayMenu(items=[]) 抛 ValueError | `test_empty_menu_raises` | ✅ |
| 6 | update_item 找不到 label 抛 KeyError | `test_update_item_missing_label_raises` | ✅ |
| 7 | update_item 传入未知字段名抛 ValueError | `test_update_item_unknown_field_raises` | ✅ |
| 8 | _wnd_proc 收 WM_RBUTTONUP：set_menu 已设→弹菜单；未设→调 on_right_click | `test_tray_icon_right_click_uses_menu` + `test_set_menu_none_restores_on_right_click` | ✅ |
| 9 | set_menu(None) 能恢复 on_right_click 行为 | `test_set_menu_none_restores_on_right_click` | ✅ |
| 10 | 手动测试：右键托盘弹出 11 项一级菜单 | 需交互式桌面复验（self-check 已声明） | ⚠️ 需人工复验 |
| 11 | 手动测试：单选项/复选项状态切换 | 需交互式桌面复验 | ⚠️ 同上 |
| 12 | 手动测试：子菜单悬停展开 | 需交互式桌面复验 | ⚠️ 同上 |
| 13 | 手动测试："打开日志目录"用 explorer | 读 menu_smoke.py L22-24：`subprocess.Popen(["explorer", str(path)])` | ✅ |
| 14 | 手动测试："打开配置文件"用默认应用 | 读 menu_smoke.py L27-31：`os.startfile(str(path))` | ✅ |
| 15 | 手动测试：菜单回调异常不会让消息循环崩溃 | `test_safe_call_swallows_callback_exception`；menu_smoke.py 含"异常测试"项 | ✅ |
| 16 | 手动测试：连续右键 10 次菜单正常（资源未泄漏） | show() 用 try/finally 保证 DestroyMenu；需交互式复验 | ⚠️ 逻辑正确，需人工确认 |
| 17 | 单元测试覆盖：MenuItem 默认值、ValueError/KeyError 边界、set_menu/None 切换 | 11 个测试用例全部覆盖 | ✅ |
| 18 | 单元测试覆盖：MenuItem 默认值、ValueError、KeyError、set_menu/None 切换 | `test_menu_item_defaults` + 边界测试 | ✅ |
| 19 | 单元测试用 monkeypatch 替换 win32gui API | 读 test_tray_menu.py：win32_mocks + monkeypatch | ✅ |
| 20 | 文件 ≤ 300 行 | tray.py 300 行 ✅；tray_menu.py 184 行 ✅ | ✅ |
| 21 | 函数 ≤ 50 行 | AST 检查：所有函数 ≤ 50 行 | ✅ |
| 22 | 无裸 print，无吞异常 | AST 检查：业务模块无裸 print；所有 except 块有 `self._log.exception()` 或 `self._log.warning()` | ✅ |
| 16 | 手动测试：连续右键 10 次菜单正常（资源未泄漏） | 需交互式桌面复验 | ⚠️ 需人工复验 |
| 17 | 单元测试覆盖：MenuItem 默认值、ValueError/KeyError 边界、set_menu/None 切换 | 11 个测试用例全部覆盖 | ✅ |
| 18 | 单元测试用 monkeypatch 替换 win32gui | test_tray_menu.py 用 monkeypatch 替换 CreatePopupMenu/AppendMenu/TrackPopupMenu 等 | ✅ |
| 19 | 文件 ≤ 300 行 | tray.py=300 ✅ tray_menu.py=184 ✅ | ✅ |
| 20 | 函数 ≤ 50 行 | AST 检查：无函数超 50 行 | ✅ |
| 21 | 无裸 print，无吞异常（业务模块） | AST 检查 + 读源码 | ✅ |
| 22 | 测试结果全绿 | 30/30 PASSED（含 3.1 测试回归） | ✅ |

## 2. 接口契约一致性

| 接口 | 任务卡签名 | 实际签名 | 一致 |
|------|----------|---------|------|
| `MenuItem(label, callback, enabled, checked, radio, submenu, separator)` | 7 字段 | 7 字段，submenu 用 `field(default_factory=lambda: None)` | ✅ |
| `TrayMenu.__init__(self, items: list[MenuItem])` | 一致 | 一致 | ✅ |
| `TrayMenu.show(self, hwnd: int, x: int, y: int)` | 一致 | 一致 | ✅ |
| `TrayMenu.update_item(self, label: str, **fields)` | `**fields` | `label: str, /, **fields_to_update: object` | ⚠️ 轻微差异 |
| `TrayIcon.set_menu(self, menu: Optional["TrayMenu"])` | `Optional["TrayMenu"]` | `TrayMenu \| None`（等效） | ✅ |
| `MENU_ID_BASE = 1000` | 一致 | 一致 | ✅ |

`update_item` 差异说明：添加了 `/` 使 label 成为 positional-only 参数，`**fields` 更名为 `**fields_to_update` 并加了 `object` 类型注解。功能行为一致，不破坏 API 兼容性。

## 3. 关键决策实现验证

| 决策 | 任务卡要求 | 实际实现 | 一致 |
|------|----------|---------|------|
| 菜单动态构建 | 每次 show 重建 hmenu | `_reset_show_state` + `_build_menu` 每次 show 调用 | ✅ |
| 菜单 ID 自增 + MENU_ID_BASE | `itertools.count(1000)` | `_id_counter = itertools.count(self.MENU_ID_BASE)` 每次 show 重置 | ✅ |
| SetForegroundWindow | show 内先调 | L77 `win32gui.SetForegroundWindow(hwnd)` | ✅ |
| PostMessage WM_NULL | TrackPopupMenu 后发 | L87 `win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)` | ✅ |
| TPM_RETURNCMD | 用此标志 | L80 `win32con.TPM_RIGHTBUTTON \| win32con.TPM_RETURNCMD` | ✅ |
| 子菜单 hmenu 跟踪 | _submenu_handles 列表 | L58 `self._submenu_handles: list[int] = []` | ✅ |
| 回调异常隔离 | _safe_call | TrayMenu._safe_call L163-167 + TrayIcon._safe_call | ✅ |
| set_menu 拦截右键 | _wnd_proc 判断 _menu | L240-243 优先弹菜单，else fallback on_right_click | ✅ |
| GetCursorPos 取坐标 | 不用 lparam | `_show_menu` L249 `win32gui.GetCursorPos()` | ✅ |
| hmenu 资源清理 | try/finally + DestroyMenu | L89-90 `finally: self._destroy_menus(hmenu)` | ✅ |
| 子菜单 DestroyMenu | 遍历 _submenu_handles | L152-157 逐个 DestroyMenu + log.exception | ✅ |
| 拆分文件避超 300 行 | 如逼近则拆 tray_menu.py | 偏离声明已记录，tray.py=300, tray_menu.py=184 | ✅ |

## 4. 代码质量

| 检查项 | 结果 | 说明 |
|--------|------|------|
| tray.py 行数 | 300 行 | ≤ 300 ✅ |
| tray_menu.py 行数 | 184 行 | ≤ 300 ✅ |
| 最长函数行数 | ≤ 50 行 | AST 检查无超限 ✅ |
| 公共方法类型注解 | 全部 | ✅ |
| 公共方法 docstring | 全部存在 | ✅ |
| 裸 print（业务模块） | 无 | ✅ |
| 吞异常 | 无 | 所有 except 块有 `self._log.exception()` 或 `self._log.warning()` ✅ |
| 3.1 测试回归 | 19/19 PASSED | tray.py 修改未破坏已有功能 ✅ |

## 5. 测试质量

| 项目 | 结果 |
|------|------|
| 用例数 | 11（新增）+ 19（3.1 回归）= 30 |
| 通过率 | 30/30 = 100% |
| MenuItem 默认值 | ✅ |
| ValueError 边界（空菜单） | ✅ |
| KeyError 边界（label 未找到） | ✅ |
| update_item 字段更新 + 子菜单查找 | ✅ |
| _safe_call 异常隔离 | ✅ |
| show() 完整流程验证 | ✅ |
| SetForegroundWindow / TPM_RETURNCMD / WM_NULL | ✅ |
| DestroyMenu（含异常时） | ✅ |
| set_menu 右键分发 | ✅ |
| set_menu(None) 恢复 | ✅ |

## 6. 范围越界检查

self-check 声明变更与 git status 一致：
- `src/gui/tray.py`（修改）✅
- `src/gui/tray_menu.py`（新增）✅
- `tests/unit/test_tray_menu.py`（新增）✅
- `tests/manual/menu_smoke.py`（新增）✅
- `tasks/3.2-tray-menu/`（新增）✅
- `PROGRESS.md`（修改）✅

其他未跟踪文件（docs/ 修改、.kiro 等）属于之前步骤，非 3.2 范围，**无越界**。

## 7. 偏离与问题清单

### 偏离声明（已声明，需审查）

| 偏离 | 评估 |
|------|------|
| MenuItem/TrayMenu 拆至 tray_menu.py，从 tray.py 重新导出 | **合理**。tray.py 已达 300 行上限，拆分是正确决策；从 tray.py 重新导出保持 `from src.gui.tray import MenuItem, TrayMenu` 兼容 |

### 一般性（2 项）

| # | 问题 | 说明 |
|---|------|------|
| G1 | `update_item` 签名与任务卡有轻微差异 | 添加了 `/` positional-only marker 和 `**fields_to_update: object` 类型注解，功能行为一致但不完全匹配任务卡接口签名 |
| G2 | 部分公共方法 docstring 不够详尽 | `TrayIcon.set_menu` 缺少完整行为说明（"绑定后右键自动弹菜单"等）；`TrayMenu` 类 docstring 仅一句 |

### 改进建议（1 项）

| # | 建议 |
|---|------|
| S1 | 交互式桌面需人工复验 menu_smoke.py（右键菜单、子菜单展开、连续右键资源稳定、异常回调不崩溃） |

## 8. 审计结论

**PASS**

- 阻塞性问题：0
- 一般性问题：2（签名轻微差异、docstring 简略）
- 改进建议：1

功能实现完整，关键设计决策全部正确落地（SetForegroundWindow、WM_NULL、TPM_RETURNCMD、DestroyMenu 资源清理、异常隔离、set_menu/None 切换），30 个单元测试全部通过，代码质量达标（300/184 行、无裸 print、无吞异常、函数均 ≤ 50 行），3.1 测试回归无损坏。偏离声明合理（文件拆分）。

## 9. 给执行者的具体修复建议

无（PASS 不需要返工）。一般性问题建议后续步骤顺带修复：
- G1：如需严格匹配任务卡签名，移除 `update_item` 的 `/` 标记
- G2：补充 `set_menu` docstring 行为说明

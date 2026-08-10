# 自检报告：6.4-fix 托盘完整右键菜单接入

> 执行者：Codex GPT-5
> 完成时间：2026-05-20 11:43:00；追加修复：2026-05-20 15:12:00；二次修复：2026-05-20 15:22:00；三次修复：2026-05-20 15:33:00；规则更新：2026-05-20 15:38:18
> 测试状态：PASSED（单元回归 410/410；追加回归 50/50；二次回归 97/97；三次回归 99/99）

## 1. 实现产物

- `src/gui/tray_app_menu.py`（新增）：完整菜单结构、菜单状态引用和回调实现。
- `src/gui/tray_app.py`（修改）：继承菜单 mixin；暂停状态纳入状态推导；轮询更新菜单状态文本。
- `src/gui/tray.py`（修改）：新增 `WM_RUN_MENU_CALLBACK` 和待执行回调队列，右键菜单选中项通过窗口消息延后到下一轮托盘消息循环执行。
- `src/gui/tray_menu.py`（修改）：支持 `execute_callback=False` 时只返回选中的菜单回调；根菜单销毁时由系统释放子菜单，避免重复销毁无效句柄。
- `src/gui/dialogs.py`（修改）：`FolderPairDialog` 捕获 `grab_set()` 失败，降级为普通置前窗口继续显示。
- `src/gui/exclude_dialog.py`（修改）：`ExcludeRulesDialog` 捕获 `grab_set()` 失败，降级为普通置前窗口继续显示。
- `tests/unit/test_tray_app.py`（修改）：由三项占位菜单断言改为完整菜单断言，并覆盖暂停/恢复、手动同步、配置菜单回调。
- `tests/unit/test_tray_menu.py`（修改）：覆盖菜单销毁后才执行回调，防止 `FolderPairDialog/ExcludeRulesDialog` 的 `grab_set()` 再次失败。
- `docs/code-map.md`、`PROGRESS.md`（修改）：同步记录主程序已接入完整菜单、托盘菜单弹窗修复，以及新增的 BUG 修复双地图规则。

## 2. 验收结果

- ✓ `TrayApp` 已绑定完整菜单，而不是三项占位菜单
- ✓ 暂停/恢复同步调用 `pause_all/resume_all`
- ✓ 手动同步遍历当前 pair 并调用 `trigger_manual_sync`
- ✓ 同步模式、冲突处理、删除策略、日志级别写入 `Config.set`
- ✓ 冲突策略同步到运行中的 `_resolver.set_strategy`
- ✓ 删除策略同步到运行中的 `_syncer.delete_strategy`
- ✓ 文件夹对管理复用 `FolderPairDialog`
- ✓ 排除规则复用 `ExcludeRulesDialog`
- ✓ 文件夹对管理/排除规则的 Tk 弹窗回调通过托盘窗口自定义消息延后执行，避免 `grab failed: another application has grab`
- ✓ 文件夹对管理/排除规则弹窗自身对 `grab_set()` 失败做降级，不再因已有 grab 直接退出
- ✓ 子菜单不再手动重复销毁，避免 `DestroyMenu` 无效句柄日志噪音
- ✓ 开机自启复用 `src/startup.py`
- ✓ 打开日志目录与配置文件复用路径工具
- ✓ 新增文件 `src/gui/tray_app_menu.py` 为 296 行，未超过 300 行
- ✓ 已按新规则同步更新双地图：`PROGRESS.md` 与 `docs/code-map.md`

## 3. 测试结果

```text
python -m pytest tests\unit\test_tray_app.py tests\unit\test_tray.py tests\unit\test_tray_menu.py -q
64 passed in 1.74s

python -m pytest tests\unit -q
410 passed in 17.35s

python -m pytest tests\unit\test_tray_menu.py tests\unit\test_tray_app.py tests\unit\test_folder_pair_dialog.py -q
50 passed in 1.15s

python -m pytest tests\unit\test_tray.py tests\unit\test_tray_menu.py tests\unit\test_tray_app.py tests\unit\test_folder_pair_dialog.py tests\unit\test_exclude_dialog.py -q
97 passed in 2.92s

python -m pytest tests\unit\test_folder_pair_dialog.py tests\unit\test_exclude_dialog.py tests\unit\test_tray.py tests\unit\test_tray_menu.py tests\unit\test_tray_app.py -q
99 passed in 2.20s
```

pytest 退出时仍有 Windows 临时目录 `pytest-current` 清理权限警告，退出码为 0，不影响测试通过结论。

## 4. 已知遗留

- `tests/integration/test_manager_basic.py::test_recover_requeues` 仍失败，断言恢复队列大小为 1 但实际为 0；该问题复现于本次修改前后，和托盘菜单无关。
- 打包后的真实 exe 仍需人工复验：右键菜单完整显示、子菜单展开、管理文件夹对/排除规则弹窗可打开且无 `grab failed`。

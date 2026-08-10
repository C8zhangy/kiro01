# 自检报告：3.2 托盘右键菜单与状态切换

> 执行者：executor-window
> 完成时间：2026-05-19 10:06:26
> 任务卡版本：3.2-v1
> 测试状态：PASSED

## 1. 文件变更清单
- src/gui/tray.py（修改）
- src/gui/tray_menu.py（新增）
- tests/unit/test_tray_menu.py（新增）
- tests/manual/menu_smoke.py（新增）
- tasks/3.2-tray-menu/status.md（修改）
- tasks/3.2-tray-menu/self-check.md（新增）
- PROGRESS.md（修改）

## 2. 偏离声明
第 1 节：为满足文件 ≤300 行，MenuItem / TrayMenu 拆至 src/gui/tray_menu.py，并从 src.gui.tray 重新导出；needs_review=no。

## 3. 已知问题
当前执行环境无法验证真实托盘菜单交互；需在交互式桌面运行 tests/manual/menu_smoke.py 复验。

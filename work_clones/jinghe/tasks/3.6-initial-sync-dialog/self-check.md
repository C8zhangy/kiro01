# 自检报告：3.6 首次同步策略弹窗

> 执行者：Codex GPT-5.5 executor
> 完成时间：2026-05-19 14:48:01
> 任务卡版本：3.6-v1
> 测试状态：PASSED

## 1. 文件变更清单
- src/gui/initial_sync_dialog.py（新增）
- src/gui/dialogs.py（修改：导出 InitialSyncDialog 与策略常量）
- tests/unit/test_initial_sync_dialog.py（新增）
- tests/manual/initial_sync_smoke.py（新增）

## 2. 偏离声明
第 5 节：因 src/gui/dialogs.py 已 291 行，为满足整体 ≤300 行约束，按任务卡说明拆出 src/gui/initial_sync_dialog.py，并在 dialogs.py 保留导出入口；needs_review：否。

## 3. 已知问题
手动 smoke 脚本需要真实桌面交互；本次已完成编译检查，未自动打开阻塞式 GUI。

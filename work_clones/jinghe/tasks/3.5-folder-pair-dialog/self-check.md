# 自检报告：3.5 文件夹对管理弹窗

> 执行者：Codex GPT-5.5 executor
> 完成时间：2026-05-19 14:24:25
> 任务卡版本：3.5-v1
> 测试状态：PASSED

## 1. 文件变更清单
- src/gui/dialogs.py（新增）
- tests/unit/test_folder_pair_dialog.py（新增）
- tests/manual/folder_pair_smoke.py（新增）

## 2. 偏离声明
无

## 3. 已知问题
手动 smoke 脚本需要真实桌面交互；本次已完成编译检查，未自动打开阻塞式 GUI。

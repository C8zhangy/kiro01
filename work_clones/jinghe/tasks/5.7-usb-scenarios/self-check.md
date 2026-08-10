# 自检报告：5.7 移动硬盘场景测试

> 执行者：执行者-Sonnet 4.6
> 完成时间：2026-05-20 07:38:33
> 任务卡版本：5.7-v1
> 测试状态：PASSED（--help 输出正常，单元回归 385/385）

## 1. 文件变更清单

- tests/manual/usb_scenarios.md（新增：11 条手动测试清单 U1~U11 + 报告模板）
- tests/manual/usb_test_helpers.py（新增：generate_test_data/verify_consistency/cleanup/detect_filesystem，284 行）
- tests/manual/usb_test_cli.py（新增：CLI 入口，96 行，从 helpers 拆分以满足 300 行限制）

## 2. 偏离声明

- CLI 代码拆分到 `usb_test_cli.py`：helpers.py 含 CLI 时超 300 行，拆分后 helpers.py 284 行、cli.py 96 行，`python usb_test_helpers.py --help` 仍正常工作。

## 3. 已知问题

无（手动测试需真实 USB 硬件，由用户后续执行）

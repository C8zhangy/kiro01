# 自检报告：6.2-fix 启动集成 + 单实例互斥

> 执行者：Codex GPT-5
> 完成时间：2026-05-20 08:26:00
> 任务卡版本：6.2-fix-v1
> 测试状态：PASSED（单元回归 392/392）

## 1. 文件变更清单

- src/single_instance.py（新增：Windows CreateMutexW 单实例锁，支持非 Windows noop、release 幂等）
- src/main.py（修改：启动最早处获取 SingleInstance；重复启动时 MessageBoxW 提示并退出；初始化后启动 SyncManager.start/recover 和 TrayApp.run；退出时 shutdown + release）
- tests/unit/test_single_instance.py（新增：覆盖首次获取、重复实例、释放幂等、非 Windows 分支）
- tests/unit/test_main.py（修改：main 入口改为 fake runtime 测试，覆盖锁失败提示、启动顺序、托盘运行、shutdown）
- tasks/6.2-fix-startup/status.md（修改：状态更新为 auditing）
- tasks/6.2-fix-startup/self-check.md（新增：本自检报告）
- PROGRESS.md（修改：当前进度更新为等待审计）

## 2. 偏离声明

- `main()` 在获取 Mutex 失败路径也会执行 `instance.release()`：任务卡示例在失败后直接返回，但 `CreateMutexW` 对已存在 Mutex 仍返回句柄；释放后来者句柄可避免进程退出前句柄泄漏。
- `manager.shutdown(timeout=5.0)` 通过 `_shutdown_manager()` 包装：保证异常退出路径也会尝试清理，同时避免 shutdown 自身异常覆盖原退出码。

## 3. 已知问题

- 未做真实 exe 双击托盘验证；本轮完成的是代码集成和单元验证。真实"再次双击 exe 弹已运行提示"仍需在打包产物上人工复验。
- `python -m pytest tests/unit -q` 结果为 392 passed；pytest 进程结束后出现一次被忽略的 Windows 临时目录清理 PermissionError，不影响测试通过状态。

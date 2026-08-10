# 审计报告：6.2-fix 启动集成 + 单实例互斥

> 审计员：auditor (Kiro / Opus 4.6)
> 审计时间：2026-05-20 09:15:01
> 任务卡版本：6.2-fix-v1
> 前次审计：无（首次审计）

## 结论：PASS

## 1. 版本校验

| 项 | 值 |
|----|-----|
| task-card 版本 | 6.2-fix-v1 |
| 产出文件 | `single_instance.py`(66行) + `main.py`(184行, 修改) + 新增/修改测试 |
| 单元测试 | 17/17 通过（test_single_instance 4 + test_main 13） |
| 单元回归 | 392/392 通过 |

## 2. 验收标准逐项核验

| # | 验收标准 | 结果 | 说明 |
|---|---------|------|------|
| 1 | single_instance.py 存在，含 SingleInstance 类 | ✅ | 66行 |
| 2 | acquire() 首次返回 True | ✅ | mock 测试通过 |
| 3 | acquire() 第二进程返回 False | ✅ | mock GetLastError=183 测试通过 |
| 4 | release() CloseHandle | ✅ | L60 |
| 5 | release() 幂等 | ✅ | handle=None → return |
| 6 | 非 Windows acquire 返回 True | ✅ | L33-35 |
| 7 | main() 启动获取 Mutex | ✅ | L110, L113 |
| 8 | 获取失败弹 MessageBoxW | ✅ | L146-158, 测试通过 |
| 9 | 弹窗后返回 0 | ✅ | L115 |
| 10 | main() start()+recover() | ✅ | L125-126 |
| 11 | main() TrayApp.run() | ✅ | L129-130 |
| 12 | 退出后 manager.shutdown() | ✅ | L138 _shutdown_manager |
| 13 | finally 释放 SingleInstance | ✅ | L139 |
| 14 | MessageBoxW（不依赖 tkinter） | ✅ | L151 |
| 15-17 | 真实 exe 双击验证 | ⏳ | 需打包后人工验证（6.2 范畴） |
| 18 | 无裸 print | ✅ | 0 匹配 |
| 19 | 类型注解+docstring | ✅ | |
| 20 | single_instance.py ≤300行 | ✅ | 66行 |
| 21 | main.py ≤300行 | ✅ | 184行 |
| 22 | pytest 全绿 | ✅ | 392/392 |

## 3. 代码审查

### 正面

- `SetLastError(0)` 在 CreateMutexW 前调用，避免残留错误码干扰（比 task-card 示例更健壮）
- `_shutdown_manager()` 包装异常，避免 shutdown 失败覆盖原退出码
- acquire 失败路径也执行 `instance.release()`，避免后来者句柄泄漏
- handle 为 None 时 acquire 返回 `_is_first`，防止重复 acquire 误判

### 一般性问题

无。

## 4. 待打包验证项

| # | 验证项 | 说明 |
|---|--------|------|
| 1 | 双击 exe 托盘图标出现 | 需真实 exe |
| 2 | 再次双击弹"已在运行" | 需真实 exe |
| 3 | 原进程不受影响 | 需真实 exe |

这些属于步骤 6.2 打包验证范畴，不阻塞 6.2-fix。

## 5. 总结

19/19 可自动验证的验收标准全部通过。3 项需真实 exe 验证的项目属于 6.2 范畴。代码质量高于 task-card 示例（SetLastError 前置、_shutdown_manager 包装、句柄泄漏防护）。步骤 6.2-fix 通过审计。

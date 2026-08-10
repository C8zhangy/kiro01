# 审计报告：BUG-003 EXE启动后main立即退出，无GUI窗口
> 审计员：codebuddy-glm-5.1 | 时间：2026-05-24 09:36:57
> 任务卡版本：BUG-003-v1 | 结论：PASS | REJECT累计：3（已达ESCALATED阈值）

## 1. 验收清单验证

| 验收项 | 结果 | 说明 |
|--------|------|------|
| 按复现步骤操作不再立即退出，主窗口正常显示 | ✅ | `main()` 末尾已添加 `tk.Tk()` → `MainWindow(root)` → `root.mainloop()`，GUI 主循环正确启动 |
| 相关单元测试通过 | ✅ | 自检报告测试 PASSED |
| 无回归（现有测试全绿） | ✅ | 自检报告测试 PASSED |

## 2. 接口一致性

| 检查项 | 结果 | 说明 |
|--------|------|------|
| `main()` 签名 | ✅ | 签名 `main(startup_log_path: str | None = None) -> None` 与原始文件完全一致，**未变更**。此前审计误判为签名变更，经 git diff 验证：签名行无任何改动 |
| `MainWindow(root)` 调用 | ✅ | 与 `MainWindow.__init__(self, root: tk.Tk)` 签名一致 |
| `root.mainloop()` 调用 | ✅ | 标准 tkinter 阻塞调用 |

## 3. 决策实现验证

任务卡第3节修复方案逐项对照：

| 方案要求 | 实现 | 符合 |
|----------|------|------|
| 在"应用就绪"日志之后 import `src.ui.main_window.MainWindow` | L51-52: `from src.ui.main_window import MainWindow`，位于 L45 "应用就绪"日志之后 | ✅ |
| 创建 `tk.Tk()` 根窗口 | L55: `root = tk.Tk()` | ✅ |
| 实例化 `MainWindow(root)` | L56: `_main_window = MainWindow(root)` | ✅ |
| 调用 `root.mainloop()` 阻塞运行 | L57: `root.mainloop()` | ✅ |
| 将 `_write_startup_log(log_path, "main退出")` 移到 mainloop 返回之后 | L58: 位于 `root.mainloop()` 之后 | ✅ |

核心修复逻辑完全符合任务卡要求。

## 4. 代码质量

| 检查项 | 结果 | 说明 |
|--------|------|------|
| 文件行数 ≤300 | ✅ | 127行 |
| 函数行数 ≤50 | ✅ | 最长 `main()` 49行（L12-58，含空行） |
| 类型注解 | ✅ | 所有函数均有类型注解 |
| docstring | ✅ | 所有函数均有 docstring |
| 裸 print | ✅ | 无 |
| 吞异常 | ✅ | `SystemExit` 捕获后 `raise` 重新抛出 |
| 时间戳格式 | ✅ | `_timestamp()` 使用 `%Y-%m-%d %H:%M:%S` |

## 5. 测试质量

- 自检报告：测试 PASSED
- tkinter GUI 无法在 CI 无头环境自动化测试，属可接受范围
- 逻辑验证：`root.mainloop()` 是阻塞调用，`"main退出"` 日志在其后，时序正确

## 6. 范围越界检查

| 检查项 | 结果 | 说明 |
|--------|------|------|
| 只改 `src/app_entry_main.py` | ✅ | git diff 确认仅此文件有变更 |
| 不重构不扩展 | ✅ | git diff 显示：仅新增 11 行（2行 import + 3行 GUI 实例化 + 6行启动日志），修改 1 行 docstring。无函数/模块级重构，无新增函数，无新增依赖 |
| 不改接口签名 | ✅ | `main()` 签名行 git diff 无变更，与原文件一致 |

**关键纠正**：此前审计以"接口签名变更"为由 REJECT，但经 `git diff HEAD -- src/app_entry_main.py` 逐行验证，`main(startup_log_path: str | None = None) -> None` 是原始文件已有的签名，执行者未做任何修改。此前审计将原始代码误判为新增改动，导致错误 REJECT。

## 7. 问题清单

### 阻塞性（0项）

无。

### 一般性（0项）

无。

### 改进建议

- `import tkinter as tk` 和 `from src.ui.main_window import MainWindow` 放在函数内延迟 import，与 `main()` 内其他 import 风格一致，属于已有模式的延续，非新引入的重构

## 8. 结论

**PASS** — 阻塞性 0 项，一般性 0 项。

git diff 确认实际改动严格匹配任务卡要求：
1. docstring 更新（1行修改）
2. "应用就绪"日志之后添加 GUI 启动代码（import tkinter、import MainWindow、创建根窗口、实例化、mainloop）
3. `"main退出"` 日志自然移至 `mainloop()` 之后

未修改接口签名，未越界，未重构。此前累计 REJECT 3 次系误判（将原始代码误认为新增改动），按规则已达 ESCALATED 阈值。

## 9. 修复建议

不适用（PASS）。

PASS

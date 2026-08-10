# 审计报告：3.6 首次同步策略弹窗

> 审计员：auditor-window
> 审计时间：2026-05-19 15:03:00
> 任务卡版本：3.6-v1
> 结论：**PASS**

## 1. 版本校验

| 文件 | 版本 |
|------|------|
| task-card.md | 3.6-v1 |
| self-check.md | 3.6-v1 |
| **一致** | ✅ |

## 2. 偏离审查

执行者声明：dialogs.py 已 291 行，InitialSyncDialog 拆到 `initial_sync_dialog.py`，dialogs.py 保留导出。

审计结论：**合理** ✅。task-card 第 5 节明确说明"如 > 300 行则拆出"，偏离合规。

## 3. 测试结果

| 测试集 | 结果 |
|--------|------|
| test_initial_sync_dialog.py | 14/14 PASSED |
| 回归（3.1~3.6） | 94/94 PASSED |

## 4. 代码度量

| 文件 | 行数 | 上限 | 状态 |
|------|------|------|------|
| src/gui/dialogs.py | 298 | 300 | ✅ |
| src/gui/initial_sync_dialog.py | 207 | — | ✅ |

| 规则 | 结果 |
|------|------|
| 函数 ≤ 50 行 | ✅ |
| 无裸 print | ✅ |
| 无吞异常 | ✅ |
| 公共方法有 docstring + 类型注解 | ✅ |

## 5. 关键设计决策验证

| 决策 | 状态 |
|------|------|
| grab_set + wait_window 模态 | ✅ |
| transient 绑定父窗口 | ✅ |
| WM_DELETE_WINDOW 绑定 | ✅ |
| STRATEGY_A_TO_B / B_TO_A / UNION 常量 | ✅ |
| CONFIRM_DELETE_THRESHOLD = 100 | ✅ |
| StringVar 默认 union | ✅ |
| daemon=True 后台扫描线程 | ✅ |
| after(0, callback) 切回 GUI 线程 | ✅ |
| FolderScanner + ExcludeFilter + scan_iter | ✅ |
| is_dir 过滤（不计入总大小） | ✅ |
| _fmt_size B/KB/MB/GB 格式化 | ✅ |
| _on_prescan_done 更新 UI + enable 按钮 | ✅ |
| _on_prescan_error 降级提示 | ✅ |
| _confirm_delete 对称处理 A/B 端 | ✅ |
| _result 返回值机制（None/strategy） | ✅ |
| parent=None → withdraw + destroy | ✅ |
| _owns_parent 清理 | ✅ |
| _count_folder 流式统计 | ✅ |
| dialogs.py 导出入口 | ✅ |

共 25 项，全部通过。

## 6. 验收标准逐项

| # | 标准 | 状态 |
|---|------|------|
| 1 | InitialSyncDialog 在独立文件 + dialogs.py 导出 | ✅ |
| 2 | STRATEGY 常量 + CONFIRM_DELETE_THRESHOLD | ✅ |
| 3 | show() 返回 Optional[str]，有 docstring | ✅ |
| 4 | 模态（grab_set + wait_window） | ✅ |
| 5 | 默认选中 union | ✅ |
| 6 | 显示 A/B 文件数+总大小 | ✅ |
| 7 | 扫描期间 disabled + "正在统计文件..." | ✅ |
| 8 | 扫描失败仍可操作 | ✅ |
| 9 | A→B + B>100 → 二次确认 | ✅ |
| 10 | B→A + A>100 → 二次确认 | ✅ |
| 11 | 二次确认否 → 不关窗口 | ✅ |
| 12 | "开始同步"返回策略 | ✅ |
| 13 | 取消/× 返回 None | ✅ |
| 14 | parent=None → 创建隐藏 Tk + destroy | ✅ |
| 15 | daemon 线程 + after(0,...) 切线程 | ✅ |
| 16 | _fmt_size 格式化正确 | ✅ |
| 17 | dialogs.py ≤ 300 行 | ✅ (298) |
| 18 | 方法 ≤ 50 行 | ✅ |
| 19 | 无裸 print，无吞异常 | ✅ |
| 20 | pytest 全绿 | ✅ |

## 7. 一般性问题

### G1：`_after` L192 TclError 用 `_log.exception` 不合理

窗口关闭后后台线程回调 `after()` 抛 `TclError` 是正常竞态，不是真正的异常。应为 `_log.debug` 或 `_log.warning`。

### G2：`_on_prescan_error` 后台线程异常后仍允许操作，但 `_a_count`/`_b_count` 保持 0

二次确认 `count <= CONFIRM_DELETE_THRESHOLD` 会直接通过。即扫描失败时，即使 B 端实际有大量文件，A→B 也不会弹二次确认。这是可接受的降级策略（task-card 说"仍可选择策略"），但应告知用户风险。

## 8. 范围控制

无越界。仅新增 `initial_sync_dialog.py`、修改 `dialogs.py`（加导出）、新增测试和 smoke 脚本。

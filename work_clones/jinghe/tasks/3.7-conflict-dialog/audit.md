# 审计报告：3.7 冲突选择弹窗

> 审计员：auditor-window
> 审计时间：2026-05-19 15:51:57
> 任务卡版本：3.7-v1
> 结论：**PASS**
> REJECT 累计次数：0

## 1. 版本校验

| 文件 | 版本 |
|------|------|
| task-card.md | 3.7-v1 |
| self-check.md | 3.7-v1 |
| **一致** | ✅ |

## 2. 验收清单独立验证

| # | 验收标准 | 验证方法 | 结果 |
|---|---------|---------|------|
| 1 | ConflictDialog 追加在 dialogs.py 或拆文件 | 读 conflict_dialog.py + dialogs.py 导出 | 拆到 conflict_dialog.py ✅ |
| 2 | make_conflict_callback(gui_root) 工厂函数存在 | L133 定义 | ✅ |
| 3 | CONFLICT_TIMEOUT_S = 1800.0 | L16 | ✅ |
| 4 | 所有公共 API 有 docstring + 类型注解 | AST 检查 | ✅ |
| 5 | 弹窗显示 rel_path、file_a/file_b、size、mtime | _build_ui L65-76 | ✅ |
| 6 | 三个按钮 KEEP_A/KEEP_B/KEEP_BOTH | L88-96 | ✅ |
| 7 | × 按钮返回 SKIP | L56 WM_DELETE_WINDOW→_on_skip | ✅ |
| 8 | worker 线程调 callback→弹窗在 GUI 线程 | L156 after(0, show_in_gui) | ✅ |
| 9 | 30 分钟超时→SKIP + WARNING | L160-164 queue.get(timeout)+log.warning | ✅ |
| 10 | GUI 关闭时 TclError→SKIP | L157-159 | ✅ |
| 11 | Lock 保证同时只一个弹窗 | L150 with lock + 测试 L160-186 | ✅ |
| 12 | "应用相同选择"缓存命中不弹窗 | L147-149 + L151-153 双重检查 | ✅ |
| 13 | reset_apply_to_all() 清空缓存 | L143-144 + callback.reset_apply_to_all L166 | ✅ |
| 14 | 先 put 再 destroy | L110 put → L112 destroy | ✅ |
| 15 | _apply_to_all 用 list[0] 模式 | L137 [None] + [0] 赋值 | ✅ |
| 16 | mtime 用 from_epoch | L128 from_epoch | ✅ |
| 17 | 负数 mtime→"未知时间" | L127-130 except ValueError | ✅ |
| 18 | 文件 ≤ 300 行 | conflict_dialog.py 168 行, dialogs.py 293 行 | ✅ |
| 19 | 方法 ≤ 50 行 | AST 检查全通过 | ✅ |
| 20 | 无裸 print，无吞异常 | AST 检查 | ✅ |
| 21 | pytest 全绿 | 15/15 PASSED | ✅ |

## 3. 接口契约一致性

| 接口 | task-card 签名 | 实际签名 | 一致 |
|------|---------------|---------|------|
| ConflictDialog.__init__ | (conflict, parent, result_queue) | (conflict, parent, result_queue, apply_to_all_ref=None) | ✅ 扩展了可选参数 |
| ConflictDialog.show | () → None | () → None | ✅ |
| make_conflict_callback | (gui_root: Tk) → Callable | (gui_root: Tk) → Callable | ✅ |
| CONFLICT_TIMEOUT_S | 1800.0 | 1800.0 | ✅ |

## 4. 关键决策实现验证

| 决策 | 实现 | 验证 |
|------|------|------|
| queue.Queue(1) + root.after(0) | L154 queue.Queue(1) + L156 after(0, show_in_gui) | ✅ |
| Lock 保护入口 | L150 with lock | ✅ |
| 30 分钟超时 | L161 queue.get(timeout=CONFLICT_TIMEOUT_S) | ✅ |
| _apply_to_all list 包一层 | L137 [None], L148/151 [0] 访问 | ✅ |
| 不用 wait_window | 源码无 wait_window | ✅ |
| 不用 grab_set | 源码无 grab_set | ✅ |
| 先 put 再 destroy | L110 put → L112 destroy | ✅ |
| mtime 用 from_epoch | L128 from_epoch + L126-130 try/except | ✅ |

## 5. 代码质量

| 项目 | 结果 |
|------|------|
| conflict_dialog.py 行数 | 168 行 ✅ |
| dialogs.py 行数 | 293 行 ✅ |
| 函数长度 | 全部 ≤ 50 行 ✅ |
| 裸 print | 无 ✅ |
| 吞异常 | 无 ✅ |
| 公共方法 docstring | 全部有 ✅ |
| 公共方法类型注解 | 全部有 ✅ |

## 6. 测试质量

- 15 个测试用例，全部 PASSED
- 覆盖：缓存命中、after 调度、TclError、超时、Lock 排队、reset、_on_choice、apply_all、_on_skip、_fmt 边界、负数 mtime、Resolution 值稳定性
- 回归：109/109 PASSED（3.1~3.7）

## 7. 范围越界检查

变更文件：
- src/gui/conflict_dialog.py（新增）✅
- src/gui/dialogs.py（加导出）✅
- tests/unit/test_conflict_dialog.py（新增）✅
- tests/manual/conflict_dialog_smoke.py（新增）✅

无越界 ✅

## 8. 偏离与问题清单

### 一般性问题（2 项）

- **G1**: `_format_mtime` L129 只捕获 `(ValueError, OSError)`，未捕获 `OverflowError`。`datetime.fromtimestamp` 对极端时间戳可能抛 `OverflowError`（非 OSError 子类），导致弹窗崩溃。风险低（实际 mtime 不太可能溢出），但防御性不足。
- **G2**: `_finish` 方法的 `_resolved` 防重入是好的，但 `_on_skip`（×按钮）和 `_on_choice`（按钮）均通过 `_finish` 走同一逻辑。如果用户快速双击按钮，第二次会被 `_resolved` 过滤——这是预期行为。但 `_on_skip` 通过 `protocol` 绑定，在窗口 destroy 后不会再触发，所以无实际问题。

### 改进建议

- G1 修复：`except (ValueError, OSError, OverflowError)` 或 `except Exception` 加 log.debug

## 9. 审计结论

**PASS** ✅

阻塞性问题 0 项，一般性问题 2 项（≤ 2），不阻塞。

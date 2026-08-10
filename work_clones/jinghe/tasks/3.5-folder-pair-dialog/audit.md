# 审计报告：3.5 文件夹对管理弹窗

> 审计员：auditor-window
> 审计时间：2026-05-19 14:27:47
> 任务卡版本：3.5-v1
> 结论：**PASS**

## 1. 版本校验

| 文件 | 版本 |
|------|------|
| task-card.md | 3.5-v1 |
| self-check.md | 3.5-v1 |
| **一致** | ✅ |

## 2. 测试结果

| 测试集 | 结果 |
|--------|------|
| test_folder_pair_dialog.py | 14/14 PASSED |
| 回归（3.1~3.5） | 80/80 PASSED |

## 3. 代码度量

| 文件 | 行数 | 上限 | 状态 |
|------|------|------|------|
| src/gui/dialogs.py | 291 | 300 | ✅ |

| 规则 | 结果 |
|------|------|
| 函数 ≤ 50 行 | ✅ |
| 无裸 print | ✅ |
| 无吞异常 | ✅ |
| 公共方法有 docstring + 类型注解 | ✅ |

## 4. 关键设计决策验证

| 决策 | 状态 |
|------|------|
| grab_set + wait_window 模态 | ✅ |
| transient 绑定父窗口 | ✅ |
| WM_DELETE_WINDOW 绑定 | ✅ |
| validate_pair @staticmethod | ✅ |
| relative_to 判断包含关系 | ✅ |
| resolve() 统一路径 | ✅ |
| _pending_add/remove/edit 暂存 | ✅ |
| askdirectory 空串处理 | ✅ |
| askyesno 删除确认 | ✅ |
| showerror 校验/ValueError 提示 | ✅ |
| _is_child 辅助函数 | ✅ |
| parent=None → withdraw + destroy | ✅ |
| Treeview ☑/☐ 模拟 + identify_column #1 | ✅ |
| Scrollbar | ✅ |
| _DialogPair 数据类 | ✅ |

共 25 项，全部通过。

## 5. 验收标准逐项

| # | 标准 | 状态 |
|---|------|------|
| 1 | dialogs.py 存在，含 FolderPairDialog（__init__、show、validate_pair） | ✅ |
| 2 | validate_pair 是静态方法，类型注解完整 | ✅ |
| 3 | 公共方法有 docstring | ✅ |
| 4 | 模态（grab_set + wait_window） | ✅ |
| 5 | 标题"管理同步文件夹对" | ✅ |
| 6 | 显示当前所有 pair | ✅ |
| 7 | 每行：启用 + A + ↔ + B | ✅ |
| 8 | 新增流程完整 | ✅ |
| 9 | askdirectory 空串 → 不新增 | ✅ |
| 10 | 编辑流程完整 | ✅ |
| 11 | 删除 + askyesno 确认 | ✅ |
| 12 | 双击 enabled 列切换 | ✅ |
| 13 | validate_pair 同一目录 | ✅ |
| 14 | validate_pair A 是 B 子目录 | ✅ |
| 15 | validate_pair B 是 A 子目录 | ✅ |
| 16 | validate_pair 目录不存在 | ✅ |
| 17 | validate_pair 合法 → None | ✅ |
| 18 | 确定按钮 → remove + add | ✅ |
| 19 | add_pair ValueError → messagebox 不关窗口 | ✅ |
| 20 | 取消/× → 不修改 manager | ✅ |
| 21 | parent=None 不报错 | ✅ |
| 22 | 文件 ≤ 300 行 | ✅ |
| 23 | 无裸 print、无吞异常 | ✅ |
| 24 | pytest 全绿 | ✅ |

## 6. 一般性问题

### G1：`_pending_edit` 是死代码

`_replace_pending_pair` 向 `_pending_edit` 写入映射，但 `_on_confirm` 从不读取。编辑操作实际通过 `_pending_remove` + `_pending_add` 组合实现，`_pending_edit` 仅在 `_on_cancel` 中被 `.clear()`。

建议：移除 `_pending_edit` 及相关代码，或如需保留编辑追踪则在 `_on_confirm` 中消费它。

### G2：现有 pair 的 enabled 切换不会持久化

用户双击切换现有 pair 的 ☑/☐ 后点确定，enabled 变更不应用到 manager。原因是 manager 接口只提供 `add_pair` / `remove_pair`，无 `set_enabled` 或 `update_pair`。

这不是本步骤的 bug（task-card 明确了 manager 接口范围），但用户可能误以为切换已生效。建议后续步骤补充 `SyncManager.set_enabled(pair_id, enabled)` 接口。

## 7. 范围控制

无越界。仅新增 `src/gui/dialogs.py`、测试文件和 smoke 脚本，未修改 manager 或其他模块。

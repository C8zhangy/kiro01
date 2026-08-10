# 审计报告：6.4-fix-manage-pairs v3.1 第二轮复审

> 审计员：GPT-5.5（异源第二轮）
> 审计时间：2026-05-21 10:06:08
> 任务卡版本：6.4-fix-v3
> 审计结论：**PASS**
> REJECT 累计次数：4（旧 3 次 + v3 异源审计 1 次；本轮无新增 REJECT）

## 1. 验收清单独立验证

| 验收项 | 验证方法 | 结果 |
|---|---|---|
| B2：`dialogs.py` 无 `except Exception: pass` | 运行 `rg -n -U "except Exception:\s*\r?\n\s*pass" .\src\gui\dialogs.py`，无匹配；人工读取 `dialogs.py:94-100`、`dialogs.py:371-376` | 通过 |
| G1：`ExcludeRulesDialog.show` 签名清理 | 读取 `src/gui/exclude_dialog.py:45`，签名为 `show(self) -> None`；调用点 `tray_app_menu.py:254` 仍为无参调用 | 通过 |
| G2：code-map 顶部版本标签 | 读取 `docs/code-map.md` 顶部，最后更新行写明 `6.4-fix v3 真正根因修复` | 通过 |
| B1：self-check 逐文件归属 | 读取 `self-check.md` §5，已按本轮 v3/v3.1、历史 untracked 运行依赖、无关历史脏改动三类逐文件说明，并明确未收编依赖的独立 git 卫生处理计划 | 通过 |
| 回归测试与全量 unit | 运行定点回归和 `pytest tests/unit -q` | 通过，定点 2 passed；全量 417 passed |
| 删除 `transient(withdrawn root)` | `rg -n "\.transient\("` 检查 `src/gui/dialogs.py`、`src/gui/exclude_dialog.py` 无源码调用；测试 fake 保留 `transient` 记录器 | 通过 |

结论：v3 的根因修复仍成立；v3.1 对前次 REJECT 的 5 条返修均已闭环。

## 2. 接口契约一致性

| 接口 | 当前实现 | 审计结果 |
|---|---|---|
| `FolderPairDialog.show` | `show(on_close: Callable[[], None] \| None = None) -> None` | 与托盘菜单刷新契约一致；确认和关闭路径会触发 `_close_and_notify` |
| `ExcludeRulesDialog.show` | `show(self) -> None` | 已移除未实现的 `on_close` 参数；现有调用方无参调用，契约一致 |
| `_close_and_notify` | `_close_and_notify(self, on_close) -> None` | 单一定义，关闭窗口后调用回调并记录回调异常 |
| `_shutdown_shared_tk_host` | `_shutdown_shared_tk_host() -> None` | `host.stop()` 异常已记录，不再吞掉 |

## 3. 关键决策实现验证

| 决策 | 代码证据 | 结果 |
|---|---|---|
| 不再绑定 withdrawn TkHost root 为 transient master | 两个 dialog 创建 `Toplevel(root)` 后只保留注释，不调用 `.transient(root)` | 通过 |
| 保留模态和置前路径 | `FolderPairDialog` 保留 `_safe_grab()` + `_bring_to_front()`；`ExcludeRulesDialog` 保留 `grab_set()`、topmost/deiconify/lift/focus_force 降级路径 | 通过 |
| 文件夹对关闭后刷新菜单 | `tray_app_menu.py` 对 `FolderPairDialog.show(...)` 传入 `post_callback(self._rebuild_menu)` | 通过 |
| TkHost shutdown 证据链不再被吞异常破坏 | `_shutdown_shared_tk_host()` 对 `host.stop()` 的异常调用 `get_app_logger(__name__).exception(...)` | 通过 |
| 文档同步 | `PROGRESS.md` 和 `docs/code-map.md` 均记录 v3/v3.1 关键修复与结转项 | 通过 |

## 4. 代码质量

| 项 | 验证结果 | 结论 |
|---|---|---|
| 文件行数 | `dialogs.py` 376 行；`exclude_dialog.py` 241 行；`test_folder_pair_dialog.py` 433 行；`test_exclude_dialog.py` 372 行 | `dialogs.py` 和两个测试文件超 300 行，属于前次已登记 G3 / PROGRESS D9 的累计技术债，不作为本轮返修阻塞 |
| 函数长度 | `FolderPairDialog.show()` 约 43 行；`ExcludeRulesDialog.show()` 约 34 行；受影响函数未超过 50 行 | 通过 |
| 类型注解/docstring | 受影响公共入口有类型注解和 docstring；`ExcludeRulesDialog.show` docstring 已不再描述 `on_close` | 通过 |
| 裸 `print` | `rg -n "print\("` 检查受影响源码无结果 | 通过 |
| 异常处理 | `dialogs.py` 中前次 B2 两处已改为 `exception(...)` 日志；未发现 `except Exception: pass` | 通过 |
| 时间戳格式 | 任务状态、自检、PROGRESS 均使用 `YYYY-MM-DD HH:MM:SS` | 通过 |

## 5. 测试质量

| 测试 | 命令 | 结果 |
|---|---|---|
| 定点回归 | `.\.venv\Scripts\python.exe -m pytest tests/unit/test_folder_pair_dialog.py::test_show_does_not_call_transient_on_withdrawn_root tests/unit/test_exclude_dialog.py::test_show_does_not_call_transient_on_withdrawn_root -q` | 2 passed |
| 全量单元 | `.\.venv\Scripts\python.exe -m pytest tests/unit -q` | 417 passed |

新增回归测试能捕获 `.transient(root)` 被重新引入。真实 exe 可见性已有 task-card 中 2026-05-21 08:03 / 08:04 的人工验收记录，本轮未重新打包验证。

## 6. 范围越界检查

`git status --short` 仍显示大量历史脏改动和 untracked 文件，工作区本身尚未干净。但前次 B1 的核心问题是 self-check 未解释这些文件，导致审计员无法判断提交边界；v3.1 已在 `self-check.md` §5 按 `git status --short` 顺序给出逐文件归属：

- §5.1：本轮 v3 + v3.1 实际改动文件，必须纳入最终提交。
- §5.2：当前运行依赖但非本轮引入的 untracked 文件，要求单独开 git 卫生任务收编。
- §5.3：与本轮无关的历史脏改动和调试/构建产物。
- §5.4：明确本轮不越界清理，也不把历史运行依赖混入 6.4-fix。

因此，B1 已从“不可审计”降为“可审计但仍有 git 卫生债”。最终提交时必须严格按 §5.1 控制 staging；§5.2 的运行依赖收编应另起任务。

## 7. 偏离与问题清单

### 阻塞性

无。

### 一般性

| ID | 问题 | 证据 | 建议 |
|---|---|---|---|
| G3 | 受影响文件存在超过 300 行的累计问题 | `dialogs.py` 376 行，两个测试文件 433/372 行 | 已登记 PROGRESS D9；下次触碰时拆分 dialog helper / test fake |
| G4 | git 卫生债仍存在，多个运行依赖文件未入版本控制 | `src/gui/tk_host.py`、`dialog_threads.py`、`tray_app_menu.py` 等仍为 untracked | 按 self-check §5.2 单独开任务收编 |

### 改进建议

| ID | 建议 | 说明 |
|---|---|---|
| I1 | 补充置前/可见路径的更细断言 | 现有测试防止 transient 回退；可追加 fake 记录 `deiconify/lift/focus_force` |
| I2 | 后续 git 卫生任务同时清理构建/调试产物 | `build_verify_*`、`dist_verify_*`、`test_output*.txt` 等应清理或纳入 `.gitignore` |

## 8. 审计结论

**PASS**。

本轮指定复审的 5 项全部通过：B2 吞异常已清除，G1 签名已清理，G2 code-map 标签已改为 v3，B1 的工作区归属说明已足够审计，`tests/unit` 独立复跑为 417 passed。剩余问题均为已登记的累计技术债或独立 git 卫生任务，不阻塞 6.4-fix v3.1 关闭。

## 9. 给执行者的具体修复建议

本轮无必须返修项。

后续提交时注意：

1. 按 `self-check.md` §5.1 精确 staging 本轮文件，不要把 §5.3 历史脏改动混入 6.4-fix。
2. 另开 git 卫生任务收编 §5.2 的运行依赖文件，尤其是 `src/gui/tk_host.py`、`src/gui/dialog_threads.py`、`src/gui/tray_app_menu.py`。
3. 下次触碰 `dialogs.py` 或两个超长测试文件时，拆分 helper/fake，处理 PROGRESS D9。

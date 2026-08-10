# 6.4-fix self-check（v3.1 — 按 v3 异源审计 REJECT 返修）

> 更新时间：2026-05-21 09:57:09
> 执行者 AI：Opus 4.7（按 v3 GPT-5.5 异源审计 REJECT 意见返修）
> 任务卡版本：6.4-fix-v3（task-card.md 顶部版本未变；本轮是按审计意见的工程清理，不动根因判断）
> needs_review：是（请 GPT-5.5 第二轮异源复审）

## 1. 实现产物（审计员请独立读以下文件）

### 1.1 本轮 v3.1 改动（按审计 5 条意见处理）

| 审计 ID | 改动文件 | 改动 |
|--------|---------|------|
| **B2** | `src/gui/dialogs.py` 第 99~100 行（约定行号，会随注释移动） | `_open_in_tk_thread` 兜底回调由 `except Exception: pass` 改为 `self._log.exception("文件夹对管理弹窗 on_close 兜底回调异常")` |
| **B2** | `src/gui/dialogs.py` 第 372~374 行（`_shutdown_shared_tk_host`） | 由 `except Exception: pass` 改为 `get_app_logger(__name__).exception("TkHost shutdown 异常（root 清理可能失败，须排查 TkHost.stop 路径）")`，恢复"root 不泄漏"的证据链 |
| **G1** | `src/gui/exclude_dialog.py` `ExcludeRulesDialog.show` | 移除 `on_close` 参数和 docstring 说明；调用方 `tray_app_menu._on_edit_exclude_rules` 本就没传该参数，且菜单结构不依赖排除规则刷新 |
| **G1** | `src/gui/exclude_dialog.py` import | 顺手清理因 G1 改动而不再使用的 `threading`、`Callable` import |
| **G2** | `docs/code-map.md` 顶部 | `6.4-fix v2 真正根因修复` 改为 `6.4-fix v3 真正根因修复` |

### 1.2 v3 主体改动（保持不变，参见 audit.md §1 已审）

| 文件 | 改动摘要 |
|------|---------|
| `src/gui/dialogs.py` | `FolderPairDialog._open_in_tk_thread` 删除 `self._window.transient(root)`；合并 `_close_and_notify` 重复定义 |
| `src/gui/exclude_dialog.py` | `ExcludeRulesDialog._open_in_tk_thread` 删除 `self._window.transient(root)` |
| `tests/unit/test_folder_pair_dialog.py` | 新增 `test_show_does_not_call_transient_on_withdrawn_root` |
| `tests/unit/test_exclude_dialog.py` | 新增 `test_show_does_not_call_transient_on_withdrawn_root` |
| `tasks/6.4-fix-manage-pairs/task-card.md` | 重写为 v3 |
| `PROGRESS.md` | 顶部时间戳/状态/最近 5 次更新 + 结转项 |
| `docs/code-map.md` | 顶部时间戳 + `gui.dialogs` / `gui.exclude_dialog` 加"不调用 transient"说明 |

### 1.3 测试结果

| 命令 | 结果 |
|------|------|
| `pytest tests/unit -q` | **417 passed**（与 v3 一致，新改动无测试失败） |
| `pytest tests/unit/test_folder_pair_dialog.py::test_show_does_not_call_transient_on_withdrawn_root tests/unit/test_exclude_dialog.py::test_show_does_not_call_transient_on_withdrawn_root` | **2 passed** |

## 5. 偏离任务卡的地方（重点关注区域）— B1 范围归属说明

针对审计 **B1（工作区范围不可审计）**，逐文件标注归属（按 `git status --short` 顺序）：

### 5.1 本轮 v3 + v3.1 实际改动文件清单（必须包含在最终提交中）

| 文件 | 状态 | 归属 |
|------|------|------|
| `src/gui/dialogs.py` | M | **本轮 v3 + v3.1**（删 transient + 改两处吞异常 + 合并 _close_and_notify） |
| `src/gui/exclude_dialog.py` | M | **本轮 v3 + v3.1**（删 transient + G1 移除 on_close 参数 + 清理 import） |
| `tests/unit/test_folder_pair_dialog.py` | M | **本轮 v3**（新增回归测试） |
| `tests/unit/test_exclude_dialog.py` | M | **本轮 v3**（新增回归测试） |
| `tasks/6.4-fix-manage-pairs/task-card.md` | ?? | **本轮 v3**（重写） |
| `tasks/6.4-fix-manage-pairs/self-check.md` | ?? | **本轮 v3 + v3.1**（即本文档） |
| `tasks/6.4-fix-manage-pairs/audit-handoff-v3.md` | ?? | **本轮 v3**（执行者交接给审计员） |
| `tasks/6.4-fix-manage-pairs/audit.md` | M | **本轮 v3**（GPT-5.5 写入审计结论） |
| `tasks/6.4-fix-manage-pairs/status.md` | M | **本轮 v3 + v3.1**（状态/角色/REJECT 累计） |
| `PROGRESS.md` | M | **本轮 v3 + v3.1**（顶部 + 结转项 + 最近 5 次） |
| `docs/code-map.md` | M | **本轮 v3 + v3.1**（顶部时间戳 + 模块说明 + G2 v2→v3 标签） |

### 5.2 当前代码运行依赖（untracked tracked-required，git 卫生历史遗留）

`git status --short` 列出但**不是本轮引入**、然而当前主程序（`python -m src` / `dist\镜合.exe`）运行依赖的文件：

| 文件 | 状态 | 归属 | 处理建议 |
|------|------|------|---------|
| `src/gui/tk_host.py` | ?? | **早期 v2 引入**（持久 Tk daemon 线程宿主）；本轮代码运行依赖 | 必须 git add 进入版本控制；建议作为单独"git 卫生"任务一次性收编（含下方两条） |
| `src/gui/dialog_threads.py` | ?? | **早期 v2 引入**（线程辅助 + 窗口置前）；当前 `dialogs.py` import `bring_window_to_front` / `set_temporarily_topmost` | 同上 |
| `src/gui/tray_app_menu.py` | ?? | **早期 v2 引入**（托盘完整菜单 mixin）；当前 `tray_app.py` 通过 `TrayAppMenuMixin` 继承 | 同上 |
| `tests/unit/test_dialog_threads.py` | ?? | 对应 `dialog_threads.py` 的单测 | 同上 |
| `src/single_instance.py` | ?? | 早期 6.5-fix 退出残留修复引入；运行依赖 | 同上（应一次性整理） |
| `tests/unit/test_single_instance.py` | ?? | 同上 | 同上 |
| `assets/icons/app.ico` | ?? | 早期 6.1 PyInstaller 配置引入 | 同上 |
| `build_exe.bat` | ?? | 早期 6.2 打包入口 | 同上 |

**重要说明**：这些文件的 untracked 状态**早于本轮 6.4-fix 任务**，不是本轮越界。但审计员 B1 指出它们"会影响干净环境构建"是对的，应在 6.4-fix 关闭前/后**单独开"git 卫生整理"任务**收编，不放在 6.4-fix 范围内。

### 5.3 与本轮无关的脏改动（早期会话遗留，git 卫生债）

以下 `M` 状态文件与本轮 6.4-fix 完全无关，是更早会话留下的修改：

| 文件 | 状态 | 早期归属 |
|------|------|---------|
| `.kiro/steering/coding-standards.md` | M | 早期编码规范更新 |
| `.kiro/steering/global-rules.md` | M | 早期全局规则迭代 |
| `START_HERE.md` | M | 早期入口文档迭代 |
| `docs/auditor-instructions.md` | M | 早期审计员速查卡更新 |
| `docs/executor-instructions.md` | M | 早期执行者速查卡更新 |
| `docs/workflow.md` | M | 早期 workflow 迭代 |
| `pyproject.toml` | M | 早期依赖/配置迭代 |
| `src/gui/tray.py` | M | 早期托盘修复（含 6.4-fix v2 涉及的 `WM_RUN_MENU_CALLBACK` / `post_callback`，非本轮 v3 改动） |
| `src/gui/tray_app.py` | M | 早期 6.5-fix 退出修复（`_shutdown_shared_tk_host()` 调用），非本轮 v3 改动 |
| `src/gui/tray_menu.py` | M | 早期托盘菜单迭代 |
| `src/utils/paths.py` | M | 早期路径模块更新 |
| `tests/unit/test_tray.py` | M | 对应 tray.py 测试更新 |
| `tests/unit/test_tray_app.py` | M | 对应 tray_app.py 测试更新 |
| `tests/unit/test_tray_menu.py` | M | 对应 tray_menu.py 测试更新 |

以下 `??` 状态产物/调试文件与本轮无关，建议清理或加入 .gitignore：

```
.kiro/steering/bug-first-protocol.md          # steering 重构产物
.kiro/steering/*.bak.20260521_070816          # steering 备份
.kiro/steering/roles/                          # 角色卡目录
.kiro/steering/planner-role.md.bak.20260521_070816
05_human_workflow/                             # 人工 workflow 笔记
build_verify_2026*/                            # 历次 PyInstaller 验证产物（应入 .gitignore）
dist_debug/, dist_verify_2026*/                # 同上
debug_console_*.txt, debug_tray.py             # 调试产物（应入 .gitignore）
test_output*.txt                               # 测试输出（应入 .gitignore）
tasks/{5.5,5.6,5.7,6.1,6.2,6.3,6.4-fix-tray-menu}/  # 历史任务文档
docs/gpt55-easy-mistakes.md                    # 模型经验文档
tests/manual/, tests/perf/                     # 手动/性能测试
version_info.txt                               # PyInstaller 版本信息
执行者AI分配表.md                                # 已标记过时的历史决策表
```

### 5.4 本轮决策

按 bug-first-protocol §3 红线「不修改与本 BUG 无关的代码」：
- **本轮不动** §5.3 的脏文件
- **本轮不 git add** §5.2 的 untracked 文件（虽然它们是运行依赖，但收编是独立的 git 卫生任务）
- **登记结转**到 PROGRESS.md，建议在 6.4-fix 关闭后单开"git 卫生整理"任务一次性处理

## 6. 已知遗留（仍在结转，本轮未处理）

- **HEAD 既有失败**：`tests/integration/test_manager_basic.py::test_recover_requeues`（已 stash 验证，与本 BUG 无关）
- **`src/utils/system.py:172` / `src/main.py:160` 两处 `except Exception: pass`**：审计 B2 只指了 dialogs.py 内的两处，这两处与本 BUG 路径无关，按 bug-first-protocol §3 不修。**登记技术债**待独立任务处理。
- **未收编的 untracked 运行依赖**（§5.2 列出）：单开"git 卫生整理"任务

## 7. REJECT 累计

| 项 | 值 |
|----|-----|
| v1/v2 历次 | 3 |
| v3 异源审计 | +1 |
| 本轮 v3.1 累计 | **4**（逼近熔断 ≥3 阈值。注意：v3 REJECT 是工程边界问题，不是根因判错；返修后请审计员按"是否清除原 REJECT 阻塞"判定，不要因为编号高就直接 ESCALATED） |

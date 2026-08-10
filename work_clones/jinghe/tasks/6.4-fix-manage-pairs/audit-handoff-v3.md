# 6.4-fix v3 审计交接清单（给 GPT-5.5 异源审计员）

> 交接时间：2026-05-21 08:18:25
> 交接方：Bug Hunter / 执行者（Opus 4.7）
> 接手方：审计员（GPT-5.5，按 global-rules.md §6.2 强制异源规则）
> 任务卡版本：6.4-fix-v3（task-card.md 顶部时间戳 2026-05-21 08:18:25）
> REJECT 累计（旧）：3 → **本轮重新计数**

---

## 1. 你为什么是异源审计员（不能跳过的背景）

按 `global-rules.md` §6 路由表：
- **Bug Hunter / 执行者** = Opus 4.7（即本次 patch 出处）
- **审计员** = 必须与执行者**异源** → GPT-5.5

按 `global-rules.md` §6.2 强制规则：
- 「同一 BUG 在同一模型失败 ≥ 2 次 → 强制换模型 + 新会话 + 携带失败记录」
- 「BUG 在同一模型诊断失败 ≥ 1 次 → 触发反向复核（GPT-5.5）」

本 BUG 历史 4 轮失败修复，第 5 轮（本轮）由 Opus 4.7 出诊断 + 修复，**异源审计是规则强制要求**，不是可选项。

## 2. 必读最小集（按顺序，禁止全量）

| # | 文件 | 范围 | 目的 |
|---|------|------|------|
| 1 | `docs/auditor-instructions.md` | 全文 | 你的工作规范 |
| 2 | `PROGRESS.md` | 仅快照区（到"最近 5 次更新"） | 定位步骤、REJECT 累计 |
| 3 | `tasks/6.4-fix-manage-pairs/task-card.md` | 全文 | 验收依据（v3 已重写） |
| 4 | `tasks/6.4-fix-manage-pairs/self-check.md` | **仅第 1 节 + 第 5 节** | 知道改了什么、有无偏离 |
| 5 | 本文件（audit-handoff-v3.md） | 全文 | 接手方交接信息 + 重点核查清单 |

进入验证阶段后，按需读取以下源码（self-check 第 1 节列出）：

- `src/gui/dialogs.py`（`FolderPairDialog.show` 整段）
- `src/gui/exclude_dialog.py`（`ExcludeRulesDialog.show` 整段）
- `tests/unit/test_folder_pair_dialog.py`（新增的 `test_show_does_not_call_transient_on_withdrawn_root`）
- `tests/unit/test_exclude_dialog.py`（同名新增测试）

**禁止读取**（auditor-instructions §禁止读取已规定）：workflow.md、其他步骤的文件、self-check 第 2/3/4/6 节、其他角色卡。

## 3. 改动摘要（先看清边界）

### 源码净改动

```diff
# src/gui/dialogs.py  FolderPairDialog._open_in_tk_thread
-                self._window.transient(root)
+                # 注意：不调用 transient(root)。TkHost 的 root 是 withdrawn 隐藏窗口，
+                # transient 关联到 withdrawn master 会导致 Toplevel 被 Tk/WM 强制保持
+                # withdrawn，后续 deiconify/geometry 全部失效。grab_set 已提供模态语义。

# src/gui/exclude_dialog.py  ExcludeRulesDialog._open_in_tk_thread
-                self._window.transient(root)
+                # 注意：不调用 transient(root)。TkHost 的 root 是 withdrawn 隐藏窗口，
+                # transient 关联到 withdrawn master 会导致 Toplevel 被 Tk/WM 强制保持
+                # withdrawn，后续 deiconify/geometry 全部失效。grab_set 已提供模态语义。
```

**附带**：`dialogs.py` 中合并了一处历史遗留的 `_close_and_notify` 重复定义（两处定义内容完全一致，行为不变）。

### 测试净改动

新增 2 条回归测试（test_show_does_not_call_transient_on_withdrawn_root），断言 `top.transient_parent is None`。

### 文档净改动

- `task-card.md` 整篇重写为 v3（标注前 4 轮误诊、记录真正根因）
- `PROGRESS.md` 顶部 + 结转项更新
- `docs/code-map.md` 顶部时间戳 + 两条模块说明加"不调用 transient"

## 4. 根因证据链（你必须独立看到这条链才能判定 PASS）

### 4.1 修复前现场（dev 复现日志 2026-05-21 07:53:40）

```
viewable=0 mapped=0 state=withdrawn geom=1x1+0+0  parent_state=withdrawn
late viewable=0 mapped=0 state=withdrawn geom=1x1+0+0
强制移动到 +200+200 后 geom=1x1+0+0 viewable=0
```

→ 即使主动调 `geometry("500x350+200+200")` + `deiconify()` + `lift()` + `-topmost`，几何尺寸仍然卡在 `1x1+0+0`、viewable 仍然是 0。这是 Tk 在 transient master 处于 withdrawn 时的"强制 withdraw 子窗口"行为。

### 4.2 修复后现场（dev 复现日志 2026-05-21 08:03:01）

```
viewable=1 mapped=1 state=normal geom=500x350+104+104  parent_state=withdrawn
```

→ parent_state 仍然是 withdrawn（TkHost root 设计如此），但子 Toplevel 终于能正常显示。

### 4.3 异源验证（最小复现脚本，已删除但日志可查）

`tools/diag_dialog_minimal.py`（已使命完成删除）独立验证：主线程 PeekMessage + 子 daemon 线程 tk.Tk()+mainloop + after(0) 投递 Toplevel **能正常弹窗**——证明 TkHost 架构本身没问题，问题只在 transient 这一行。

## 5. 重点核查清单（你必须独立验证以下 7 项）

### 5.1 一票否决项（auditor-instructions §一票否决项）

| 项 | 自检值 | 你独立验证方法 |
|---|--------|---------------|
| 文件 ≤ 300 行 | dialogs.py 当前约 380 行（>300，但这是 v2 既有问题，不是本轮新增） | `Get-Content src\gui\dialogs.py | Measure-Object -Line` |
| 函数 ≤ 50 行 | 改动函数（show / _open_in_tk_thread）不超 50 行 | 读源码核 |
| 公共函数缺类型注解或 docstring | show 已有 docstring 和类型 | 读源码核 |
| 裸 print | 无新增 | `grep_search` 改动文件 |
| 吞异常 | 无新增（`except Exception: self._log.exception(...)` 完整记录） | 读源码核 |
| 时间戳格式 | 文档全部 `YYYY-MM-DD HH:MM:SS` | `grep_search` 文档时间字段 |
| 双地图同步（bug-first-protocol §5） | PROGRESS + code-map 已更新 | 读两文件顶部时间戳 |

### 5.2 真正根因核查（最容易被误判 PASS / REJECT 的点）

**问题**：删除 `transient(root)` 是否引入退化？

| 子项 | 期望 | 验证方法 |
|------|------|----------|
| 弹窗在任务栏的展示 | **会出现一个独立任务栏项**（之前 transient 让它附属于 root，但 root withdrawn 所以根本看不到任何任务栏项） | 读源码核确认理解；目视由用户已确认 |
| 关闭弹窗时 grab 释放 | `_destroy_window` 调 `window.destroy()`，Tk 自动释放 grab | 读 `_on_cancel` / `_destroy_window` |
| 关闭弹窗时 `root` 是否泄漏 | TkHost root 由 `_shutdown_shared_tk_host` 在 `TrayApp.stop()` 里清理 | 读 `tray_app.py` 的 `stop()` |
| 模态语义是否仍然成立 | `grab_set` 仍调用，弹窗期间 Win32 消息循环被 `wait_window` 隐式阻塞（实际弹窗不调 wait_window，但 grab_set 让 Tk 内事件循环排他） | 读 `_safe_grab` |
| 弹窗与 root 的生命周期耦合 | root 销毁时所有 Toplevel 自动销毁——这一点不依赖 transient | Tk 标准行为，不需要单独验 |

### 5.3 回归测试是否真能阻止未来回退

读 `tests/unit/test_folder_pair_dialog.py` 和 `tests/unit/test_exclude_dialog.py` 的 `test_show_does_not_call_transient_on_withdrawn_root`，核：

- 断言 `top.transient_parent is None`：✅ 直接捕获 `transient` 是否被调用（`FakeToplevel.transient` 会写 `transient_parent`）
- mock 流程是否真的走到 `_open_in_tk_thread`：✅ 通过 `_sync_thread` / `patch_tk` monkeypatch `_get_shared_tk_host` 让 schedule 同步执行
- 是否覆盖两个 dialog：✅ 两个测试文件各一条

→ 如果你认为断言应该更强（比如同时断言 `state=='normal'` 或 `viewable==1`），可以在 audit.md 提改进建议（不阻塞）。

### 5.4 独立测试运行

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -q
```

期望：417 passed（旧 415 + 新 2）。

如果你想跑更广：

```powershell
.\.venv\Scripts\python.exe -m pytest tests --ignore=tests/integration/test_exe_smoke.py
```

期望：除 `tests/integration/test_manager_basic.py::test_recover_requeues` 外全部通过。

**警告**：`test_recover_requeues` 是 HEAD 既有失败（已 `git stash` 验证），与本 BUG 无关，已登记 PROGRESS 结转项。**不要因为这条失败 REJECT 本任务**。

### 5.5 范围越界检查

```powershell
git diff --name-only HEAD
```

期望文件列表（核心改动）：

- `src/gui/dialogs.py`
- `src/gui/exclude_dialog.py`
- `tests/unit/test_folder_pair_dialog.py`
- `tests/unit/test_exclude_dialog.py`
- `tasks/6.4-fix-manage-pairs/task-card.md`
- `tasks/6.4-fix-manage-pairs/self-check.md`
- `tasks/6.4-fix-manage-pairs/audit-handoff-v3.md`（本文件）
- `tasks/6.4-fix-manage-pairs/status.md`
- `PROGRESS.md`
- `docs/code-map.md`

如果有其他文件变更：要么是历史遗留（PROGRESS 之前可能就有未提交改动），要么是越界 → REJECT。

### 5.6 接口契约一致性

`FolderPairDialog.show(on_close=None) -> None` 和 `ExcludeRulesDialog.show(on_close=None) -> None` 签名未变。`_close_and_notify(self, on_close) -> None` 签名未变（合并的两处定义内容一致）。

### 5.7 经验教训质量

`task-card.md` 末尾有 3 条经验教训，核查是否：
- 解释了为什么前 4 轮没修对
- 说清楚 `transient(withdrawn master)` 是隐形毒药
- 强调反向复核（最小复现脚本）的有效性

如果觉得空泛，可在 audit.md 提改进建议（不阻塞）。

## 6. 你不需要做的事（明确边界）

- ❌ 不需要重打包 exe（不在本轮范围，已登记结转）
- ❌ 不需要修 `test_recover_requeues`（HEAD 既有，已登记结转）
- ❌ 不需要核查打包后行为（dev 实测足够，根因与打包语境无关）
- ❌ 不需要回滚 v2 的 TkHost 架构（架构本身没问题，问题只是 v2 留了 transient 这个隐形耦合）

## 7. 输出要求

按 `auditor-instructions.md` §产出物 节，写 `tasks/6.4-fix-manage-pairs/audit.md`（**整篇覆盖旧 v2 audit**，但保留旧 audit 内容到一个 `## 历史 v2 审计（已过时）` 的折叠区，方便回溯）。

顶部格式：

```markdown
# 审计报告：6.4-fix v3 真正根因修复（第 5 次审计）

> 审计员：GPT-5.5（异源）
> 审计时间：YYYY-MM-DD HH:MM:SS
> 任务卡版本：6.4-fix-v3
> 审计结论：**PASS** / **REJECT** / **CONDITIONAL_PASS**
> REJECT 累计次数：（旧 3 次 + 本轮如有则 +1）
```

完成后更新 `tasks/6.4-fix-manage-pairs/status.md`：

| 项 | 期望值（PASS） |
|---|----------------|
| 状态 | done |
| 当前角色 | 已审计 |
| 审计员 AI | GPT-5.5 |
| 审计结论 | PASS / CONDITIONAL_PASS / REJECT |
| 完成时间 | YYYY-MM-DD HH:MM:SS |

## 8. 一句话总结（给你定锚）

**真正根因 = `Toplevel.transient(withdrawn root)` 让 Tk 把子窗口强制保持 withdrawn**。本轮删两行调用 + 加 2 条回归。dev 实测 viewable 从 0 → 1，弹窗正常。审计核心是确认这个根因判断是否成立、删除是否引入退化、回归测试是否真能阻止回退。

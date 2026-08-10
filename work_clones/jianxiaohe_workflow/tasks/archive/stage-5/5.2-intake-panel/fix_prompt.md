【修复任务】5.2-intake-panel

你是执行者。审计员拒绝了你的产出，请按以下要求修复。

## 修复规则
- 只修复审计指出的问题，不扩大范围
- 修复后必须重新运行测试
- 修复后更新 self-check.md
- 文件 ≤ 300 行 | 函数 ≤ 50 行

## 原任务卡（目标参考）
# 任务卡：5.2-intake-panel 样本入库面板
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 01:49:02 | 版本：5.2-intake-panel-v1
> 对应：docs/dev-steps 步骤 5.2

---

## 1. 任务范围

**做什么**：
- 新建 `src/ui/panel_sample_intake.py`，实现样本入库面板
- 文件选择（已人工标注的 xlsx）、导入预览弹窗、"开始入库"按钮
- 入库完成提示（入库行数/跳过行数/冲突行数）
- 首次使用引导：samples 表为空时提示建议导入历史文件
- 打标结果直接入库：允许，弹窗提醒确认
- 标签冲突弹窗：首次拒绝→二次"跳过冲突行其余入库"
- 系统→人工覆盖二次确认弹窗（显示具体行数）

**不做什么**：
- 不修改 `dedup_engine.py` / `repo_samples.py` 等底层逻辑
- 不实现后台线程调度（仅 UI 层）

---

## 2. 依赖检查

| 依赖步骤 | 提供的接口 | 状态 |
|----------|-----------|------|
| 5.1 main_window | `MainWindow.tab_intake: ttk.Frame`、`append_log()`、`set_file_progress()`、`reset_progress()` | 已完成 |
| 4.3 dedup_engine | `ingest_samples(conn, rows, source_file, task_type, ...) -> IntakeResult` | 已完成 |
| 4.3 dedup_engine | `detect_label_conflict(conn, rows) -> list[dict]` | 已完成 |
| 4.3 dedup_engine | `IntakeResult(inserted, overwritten, skipped_conflict, import_batch_id, need_confirm)` | 已完成 |
| (间接) repo_samples | `get_sample_by_dedup_key(conn, dedup_key) -> dict | None` | 已完成 |

---

## 3. 接口契约

```python
# src/ui/panel_sample_intake.py

from dataclasses import dataclass
from pathlib import Path
import sqlite3
import tkinter as tk
from tkinter import ttk


@dataclass(frozen=True)
class IntakePreviewInfo:
    """入库预览数据。"""
    file_path: Path
    sheet_name: str
    data_start_row: int
    total_data_rows: int
    first_3_rows: list[list[str]]
    subject_kind: str          # "个人" | "对公" | "未知"
    is_from_classify: bool     # True=打标结果直接入库


@dataclass(frozen=True)
class IntakeSummary:
    """入库完成小结。"""
    inserted: int
    skipped: int
    conflict: int


class PanelSampleIntake:
    """样本入库面板，挂载于 MainWindow.tab_intake。"""

    def __init__(self, parent: ttk.Frame, main_window: "MainWindow") -> None:
        """初始化面板布局与状态。"""
        ...

    # ── 公共方法 ──

    def check_empty_guidance(self, conn: sqlite3.Connection) -> None:
        """检查 samples 表是否为空，为空时显示首次使用引导提示。"""
        ...

    # ── 回调 ──

    def on_select_files(self) -> None:
        """文件选择按钮回调，限定 .xlsx。"""
        ...

    def on_start_intake(self) -> None:
        """开始入库按钮回调，触发预览→确认→入库流程。"""
        ...

    # ── 弹窗 ──

    def show_preview_dialog(self, info: IntakePreviewInfo) -> bool:
        """导入预览弹窗（模态），确认返回 True。"""
        ...

    def show_classify_source_confirm(self) -> bool:
        """打标结果直接入库确认弹窗，确认返回 True。"""
        ...

    def show_conflict_dialog(self, conflicts: list[dict], attempt: int) -> str:
        """标签冲突弹窗。

        attempt=1 → 仅显示拒绝（返回 'reject'）。
        attempt=2 → 可选"跳过冲突行其余入库"（返回 'skip_conflict'）或取消（返回 'cancel'）。
        """
        ...

    def show_overwrite_confirm(self, need_confirm: list[dict]) -> bool:
        """系统→人工覆盖二次确认弹窗，显示具体行数。确认返回 True。"""
        ...

    def show_summary(self, summary: IntakeSummary) -> None:
        """显示入库完成小结。"""
        ...
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 面板结构 | 仿照 PanelClassify 单类模式 | 保持 UI 代码风格一致 | 不要引入额外基类 |
| 冲突弹窗状态机 | attempt 计数器(1→2) | §6.12.1 要求首次拒绝、二次允许跳过 | 用户取消后需重置 attempt |
| 首次引导检测 | SELECT COUNT(*) FROM samples | 简单准确 | 面板初始化时调用，不要每次点击都查 |
| 打标结果入库标识 | 通过文件名/来源路径判断 is_from_classify | 区分是否需要额外确认弹窗 | sidecar 文件也是 .xlsx，需明确来源 |
| 覆盖确认展示 | 弹窗显示 need_confirm 列表长度 | §6.12.1 第 6 步要求显示行数 | need_confirm 为空时跳过弹窗 |

---

## 5. 验收标准

- [ ] `PanelSampleIntake` 挂载到 `MainWindow.tab_intake`，Tab 可切换显示
- [ ] 点击"选择文件"可选择 .xlsx 文件，文件名显示在面板
- [ ] 选择后点击"开始入库"弹出预览弹窗，显示工作表/行数/前3行
- [ ] samples 表为空时，面板顶部显示引导提示文本
- [ ] 打标结果文件入库时额外弹出确认弹窗
- [ ] 标签冲突时首次弹窗只能拒绝（无跳过选项）
- [ ] 第二次触发冲突弹窗提供"跳过冲突行其余入库"选项
- [ ] 系统→人工覆盖场景弹出二次确认，显示具体行数
- [ ] 入库完成后显示小结：入库 N 行 / 跳过 N 行 / 冲突 N 行
- [ ] 入库过程中日志输出到主窗口日志区
- [ ] 所有弹窗为模态（grab_set）

---

## 6. 测试要点

- 选择非 .xlsx 文件不触发入库流程
- 空 samples 表时引导提示可见，有数据后不显示
- 预览弹窗取消后不执行入库
- 打标结果入库确认弹窗取消后中止
- 冲突弹窗 attempt=1 无跳过按钮，attempt=2 出现跳过按钮
- 用户选 reject 后 attempt 重置（下次仍从 1 开始）
- need_confirm 为空时不弹覆盖确认
- need_confirm 非空时弹窗显示正确行数，确认后调用 force_overwrite_human=True
- 入库小结数值与 IntakeResult 字段一致
- 多文件选择后逐文件处理，进度条更新


## 审计拒绝意见（必须全部修复）
# 审计报告：5.2-intake-panel 样本入库面板
> 审计员：codebuddy-glm-5.1 | 时间：2026-05-24 06:25:00
> 任务卡版本：5.2-intake-panel-v1 | 结论：PASS | REJECT累计：1

---

## 1. 验收清单验证

| # | 验收标准 | 状态 | 证据 |
|---|---------|------|------|
| 1 | `PanelSampleIntake` 挂载到 `MainWindow.tab_intake`，Tab 可切换显示 | ✅ | `main_window.py:34` 创建 `self.panel_intake = PanelSampleIntake(self.tab_intake, self)`；Tab "样本入库" 已添加 |
| 2 | 点击"选择文件"可选择 .xlsx 文件，文件名显示在面板 | ✅ | `panel_sample_intake.py:121-138`；`filedialog.askopenfilenames` 限定 `.xlsx`；显示在 `_file_list_var` |
| 3 | 选择后点击"开始入库"弹出预览弹窗，显示工作表/行数/前3行 | ✅ | `intake_dialogs.py:9-25` `show_preview_dialog` 显示 meta + 前3行；测试 `test_start_intake_ingests_selected_xlsx` |
| 4 | samples 表为空时，面板顶部显示引导提示文本 | ✅ | `panel_sample_intake.py:89-97` `_try_init_guidance`；`check_empty_guidance` 查询 `SELECT COUNT(*)`；测试 `test_empty_guidance_visible_then_hidden` |
| 5 | 打标结果文件入库时额外弹出确认弹窗 | ✅ | `panel_sample_intake.py:247-249`；`_confirm_file` 中 `if data.is_from_classify` 调用 `show_classify_source_confirm`；测试 `test_process_file_force_overwrite_after_confirm` |
| 6 | 标签冲突时首次弹窗只能拒绝（无跳过选项） | ✅ | `intake_dialogs.py:196-203` attempt=1 仅显示"拒绝入库"按钮；测试 `test_conflict_dialog_attempts` |
| 7 | 第二次触发冲突弹窗提供"跳过冲突行其余入库"选项 | ✅ | `intake_dialogs.py:204-207` attempt=2 显示"跳过冲突行其余入库"+"取消"；测试同上 |
| 8 | 系统→人工覆盖场景弹出二次确认，显示具体行数 | ✅ | `intake_dialogs.py:71-91` `show_overwrite_confirm` 显示 `len(need_confirm)` + 行号；测试 `test_show_overwrite_confirm_displays_row_count` |
| 9 | 入库完成后显示小结：入库/跳过/冲突行数 | ✅ | `panel_sample_intake.py:176-185` `show_summary`；测试 `test_process_file_summary_separates_skipped_and_conflict` |
| 10 | 入库过程中日志输出到主窗口日志区 | ✅ | `_run_selected_files` 调用 `self._mw.append_log()`，`show_summary` 追加日志 |
| 11 | 所有弹窗为模态（grab_set） | ✅ | `intake_dialogs.py:114` `_modal_dialog` 中 `dlg.grab_set()` |

## 2. 接口一致性

| 接口 | 任务卡签名 | 实际签名 | 一致 |
|------|-----------|---------|------|
| `IntakePreviewInfo` | 7 字段：file_path, sheet_name, data_start_row, total_data_rows, first_3_rows, subject_kind, is_from_classify | 7 字段完全匹配 | ✅ |
| `IntakeSummary` | 3 字段：inserted, skipped, conflict | 3 字段完全匹配 | ✅ |
| `PanelSampleIntake.__init__` | (parent: ttk.Frame, main_window: "MainWindow") -> None | 匹配 | ✅ |
| `check_empty_guidance` | (conn: sqlite3.Connection) -> None | 匹配 | ✅ |
| `on_select_files` | () -> None | 匹配 | ✅ |
| `on_start_intake` | () -> None | 匹配 | ✅ |
| `show_preview_dialog` | (info: IntakePreviewInfo) -> bool | 匹配 | ✅ |
| `show_classify_source_confirm` | () -> bool | 匹配 | ✅ |
| `show_conflict_dialog` | (conflicts: list[dict], attempt: int) -> str | 匹配 | ✅ |
| `show_overwrite_confirm` | (need_confirm: list[dict]) -> bool | 匹配 | ✅ |
| `show_summary` | (summary: IntakeSummary) -> None | 匹配 | ✅ |

**5.1 main_window 依赖接口验证**：`append_log()`, `set_file_progress()`, `reset_progress()` 均在 `MainWindow` 中定义，`tab_intake: ttk.Frame` 已创建。✅

**4.3 dedup_engine 依赖接口验证**：`ingest_samples(conn, rows, source_file, task_type, *, force_overwrite_human)` 签名匹配；`detect_label_conflict(conn, rows)` 已调用。✅

## 3. 决策实现验证

| 决策 | 任务卡选择 | 实际实现 | 一致 |
|------|-----------|---------|------|
| 面板结构 | 仿照 PanelClassify 单类模式 | `PanelSampleIntake` 单类 + 辅助模块拆分 | ✅ |
| 冲突弹窗状态机 | attempt 计数器(1→2) | `_conflict_attempt` 累计，`_resolve_conflicts` 计算当前 attempt | ✅ |
| 首次引导检测 | SELECT COUNT(*) FROM samples | `panel_sample_intake.py:110` 精确匹配 | ✅ |
| 打标结果入库标识 | 文件名/来源路径判断 is_from_classify | `sample_intake_loader.py:37-50` 关键词匹配 | ✅ |
| 覆盖确认展示 | 显示 need_confirm 列表长度 | `intake_dialogs.py:217-218` 显示行数 + 行号 | ✅ |

## 4. 代码质量

| 检查项 | 结果 |
|--------|------|
| 文件行数 ≤300 | ✅ panel_sample_intake.py=289, intake_dialogs.py=225, sample_intake_loader.py=112, sample_intake_mapper.py=283, intake_types.py=6, main_window.py=132 |
| 函数行数 ≤50 | ✅ 无超过50行的函数 |
| 类型注解 | ✅ 所有公共方法参数和返回值均有注解 |
| docstring | ✅ 所有公共方法均有 docstring |
| 裸 print | ✅ 无，全部使用 logger / messagebox |
| 吞异常 | ✅ 所有 except 均均有 logger.exception/warning/debug 记录 |
| 时间戳 | ✅ 日志使用 `datetime.now().strftime("%Y-%m-%d %H:%M:%S")` |
| frozen dataclass | ✅ IntakePreviewInfo 和 IntakeSummary 均为 frozen=True |

## 5. 测试质量

| 测试项 | 覆盖 | 结果 |
|--------|------|------|
| 非xlsx文件不触发入库 | ✅ `test_select_non_xlsx_is_rejected` | PASSED |
| 空samples表引导 | ✅ `test_empty_guidance_visible_then_hidden` | PASSED |
| 预览弹窗取消不执行入库 | ✅ monkeypatch `show_preview_dialog` 返回 False → 流程中止 | PASSED |
| 打标结果入库确认取消 | ✅ `_confirm_file` 中 classify 检查路径 | PASSED |
| 冲突弹窗 attempt=1 无跳过 | ✅ `test_conflict_dialog_attempts` | PASSED |
| 冲突弹窗 attempt=2 有跳过 | ✅ `test_conflict_dialog_attempts` | PASSED |
| need_confirm为空不弹覆盖确认 | ✅ `_confirm_overwrite` 直接返回 False | PASSED |
| need_confirm非空显示行数 | ✅ `test_show_overwrite_confirm_displays_row_count` | PASSED |
| 入库小结数值一致 | ✅ `test_process_file_summary_separates_skipped_and_conflict` | PASSED |
| 多文件逐文件处理 | ✅ `_run_selected_files` 循环 + `set_file_progress` | PASSED |
| 面板挂载验证 | ✅ `test_main_window_mounts_intake_panel` | PASSED |
| 端到端入库 | ✅ `test_start_intake_ingests_selected_xlsx` | PASSED |

**测试通过率**：9/9 = 100%

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| 是否修改 `dedup_engine.py` | ✅ 工作树未修改 |
| 是否修改 `repo_samples.py` | ✅ 工作树未修改 |
| 是否实现后台线程调度 | ✅ 无，仅 UI 层 |
| 新增文件是否都在范围内 | ✅ 6个文件均为 UI 层（面板/弹窗/类型/加载器/映射器）+ 测试 + main_window修改 |
| intake_types.py 额外文件 | ✅ 仅 re-export 类型，合理的模块拆分 |

## 7. 问题清单

### 阻塞性
无

### 一般性
1. **[G-1] `_summary_from_result` 中 `conflict=len(conflicts)` 使用前端检测的冲突列表长度**：当用户选择 `skip_conflict` 后，`ingest_samples` 内部也会跳过冲突行并返回 `skipped_conflict`。但 `conflict` 字段取的是前端 `detect_label_conflict` 的结果长度，而非 `result.skipped_conflict`。二者在正常流程中一致，但如果底层引擎跳过行数因去重逻辑不同，显示可能不精确。当前实现合理（前端检测的冲突数=用户感知的冲突数），记录为一般性。
2. **[G-2] `show_summary_dialog` 在 `intake_dialogs.py:94-107` 中定义但未被调用**：面板中 `show_summary` 直接在面板 label 显示小结，未使用独立弹窗。此函数为冗余代码，不影响功能。

### 改进建议
1. `sample_intake_mapper.py` 多处使用 `ensure_src_path()` + 延迟 import 模式，建议在模块级统一处理一次（非阻塞，仅为代码风格）

## 8. 结论

**PASS**

- 阻塞性问题：0
- 一般性问题：2（≤2）
- 所有验收标准满足，接口签名完全一致，测试全部通过，无范围越界
- 上一轮 REJECT 的 4 个阻塞问题（conflict attempt 逻辑、文件超300行、函数超50行）均已修复

## 9. 修复建议

不适用（PASS）


## 当前 self-check
# 自检报告：5.2-intake-panel 样本入库面板
> 执行者：codex | 时间：2026-05-24 05:33:50 | 任务卡版本：5.2-intake-panel-v1 | 测试：PASSED

## 1. 文件变更清单
- `src/ui/main_window.py`：修改
- `src/ui/panel_sample_intake.py`：新建
- `src/ui/intake_dialogs.py`：新建
- `src/ui/intake_types.py`：新建
- `src/ui/sample_intake_loader.py`：新建
- `src/ui/sample_intake_mapper.py`：新建
- `tests/test_panel_sample_intake.py`：新建
- `tasks/5.2-intake-panel/self-check.md、status.md、status.json`：修改

## 2. 偏离声明
无

## 3. 已知问题
无


## 工作目录
g:\60 AllProgram\07_监小盒

## 虚拟环境
g:\60 AllProgram\07_监小盒\.venv

## 完成标准
1. 审计中所有阻塞性问题(B-*)全部修复
2. 一般性问题(G-*)尽量修复
3. 测试全绿
4. 更新 self-check.md

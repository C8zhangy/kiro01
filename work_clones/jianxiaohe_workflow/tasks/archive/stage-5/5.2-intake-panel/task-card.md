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

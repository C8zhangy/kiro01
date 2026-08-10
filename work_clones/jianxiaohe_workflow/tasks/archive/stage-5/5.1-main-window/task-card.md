# 任务卡：5.1-main-window 主窗口与分类打标面板
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 01:43:22 | 版本：5.1-main-window-v1
> 对应：docs/dev-steps 步骤 5.1

## 1. 任务范围

**做什么**：
- `src/ui/main_window.py`：tkinter 主窗口框架，含 2-Tab（分类打标/样本入库）、双层进度条、5行滚动日志区
- `src/ui/panel_classify.py`：分类打标面板，含文件选择、导入预览弹窗、开始/取消按钮、完成小结、打开结果按钮

**不做什么**：
- 不实现样本入库 Tab 内容（后续步骤）
- 不实现实际打标业务逻辑（仅 UI 框架 + 回调桩）
- 不涉及列映射 / 主体管理 / 案件管理概念

## 2. 依赖检查

| 依赖步骤 | 模块 | 本步骤使用的接口 |
|----------|------|------------------|
| 1.1 config_loader | `src/bootstrap/config_loader.py` | `load_config() -> LoadedConfig`（获取 app_name、data_dir） |
| 1.2 logging_center | `src/bootstrap/logging_center.py` | 标准 logging API（`logging.getLogger()`）|
| 已有 io_layer | `src/io_layer/excel_reader.py` | `read_excel(file_path: Path) -> ExcelReadResult` |
| 已有 io_layer | `src/io_layer/sheet_identifier.py` | `identify_target_sheet(workbook, mode) -> SheetIdentifyResult` |
| 已有 feature | `src/feature/subject_kind_detector.py` | `detect_subject_kind(name: str) -> SubjectKind` |

## 3. 接口契约

```python
# === src/ui/main_window.py ===

import tkinter as tk
from tkinter import ttk
from typing import Callable

class MainWindow:
    """主窗口，管理 Tab 切换、进度条、日志区。"""

    def __init__(self, root: tk.Tk) -> None: ...

    def append_log(self, message: str) -> None:
        """追加一行日志到滚动区。格式：[YYYY-MM-DD HH:MM:SS] - [文件名] - [状态/详情]"""

    def set_file_progress(self, current: int, total: int) -> None:
        """更新上层进度条：文件 current/total。"""

    def set_row_progress(self, percent: float) -> None:
        """更新下层进度条：当前文件行级百分比 0.0~100.0。"""

    def reset_progress(self) -> None:
        """重置双层进度条为初始状态。"""

    def run(self) -> None:
        """启动主循环。"""


# === src/ui/panel_classify.py ===

from pathlib import Path
from dataclasses import dataclass

@dataclass
class PreviewInfo:
    """导入预览弹窗数据。"""
    file_path: Path
    sheet_name: str
    data_start_row: int
    first_3_rows: list[list[str]]
    subject_kind: str  # "个人" | "对公" | "未知"

@dataclass
class TaskSummary:
    """任务完成小结。"""
    total_rows: int
    retrieval_hits: int
    pending_review: int

class PanelClassify:
    """分类打标面板。"""

    def __init__(self, parent: ttk.Frame, main_window: "MainWindow") -> None: ...

    def on_select_files(self) -> None:
        """文件选择回调（多文件）。"""

    def show_preview_dialog(self, info: PreviewInfo) -> bool:
        """显示导入预览弹窗，用户确认返回 True，取消返回 False。"""

    def on_start(self) -> None:
        """开始打标按钮回调（桩）。"""

    def on_cancel(self) -> None:
        """取消按钮回调。"""

    def show_summary(self, summary: TaskSummary) -> None:
        """显示任务完成小结。"""

    def on_open_result(self) -> None:
        """打开结果文件按钮回调。"""
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| UI 框架 | tkinter + ttk | FR-UI-12 强制要求 | 不引入 ttkbootstrap 等第三方美化库 |
| 线程模型 | UI 线程 + 后台线程 `after()` 回调更新 | tkinter 非线程安全，需 `root.after()` 调度 | 直接从子线程操作控件会崩溃 |
| 日志区 | `tk.Text` 只读 + 限制 5 行滚动 | FR-UI-03，支持复制 | 需 `state=DISABLED` 切换才能追加 |
| 进度条 | 两个独立 `ttk.Progressbar` + Label | FR-UI-13 双层要求 | Label 文案需手动同步 |
| 预览弹窗 | `tk.Toplevel` 模态 | 阻塞等待用户确认/取消 | `grab_set()` 确保模态 |
| 全中文 | 硬编码中文字符串常量 | FR-UI-07 | 按钮、标签、Tab 标题均不出现英文 |

## 5. 验收标准

- [ ] `MainWindow` 启动后显示正确窗口标题（含 app_name）
- [ ] 顶层 2 个 Tab 标签为"分类打标""样本入库"，切换正常
- [ ] 双层进度条：上层显示"文件 M/N"，下层显示百分比
- [ ] `append_log()` 追加日志后自动滚动，最多保留最近内容可复制
- [ ] 日志格式符合 `[YYYY-MM-DD HH:MM:SS] - [文件名] - [状态/详情]`
- [ ] 分类打标面板包含：文件选择按钮、开始打标按钮、取消按钮、打开结果按钮
- [ ] 文件选择支持多文件（`.xlsx` 过滤）
- [ ] 预览弹窗显示：目标工作表名、数据起始行、前 3 行数据、户类
- [ ] 预览弹窗模态：确认/取消两个按钮
- [ ] 任务完成小结显示："XXX 行 | 检索命中 XX | 待复核 XX"
- [ ] 打开结果文件按钮初始禁用，完成后启用
- [ ] 全部 UI 文本为中文，无英文元素
- [ ] 不出现"列映射""主体管理""案件管理"字样

## 6. 测试要点

- 冷启动窗口能正常显示且无异常
- Tab 切换 10 次无闪烁/崩溃
- `append_log()` 连续 100 条日志不卡顿
- `set_file_progress(3, 5)` 后 Label 显示"文件 3/5"
- `set_row_progress(66.7)` 后下层进度条约 2/3
- 文件选择对话框取消后不抛异常
- 预览弹窗关闭按钮等同"取消"
- 窗口缩放后布局不错乱（最小尺寸约束）
- `on_cancel()` 期间按钮状态正确（开始禁用、取消禁用）

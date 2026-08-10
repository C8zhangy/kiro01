"""主窗口模块：管理 Tab 切换、进度条、日志区。"""
from __future__ import annotations

import logging
import tkinter as tk
import traceback
from datetime import datetime
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING, Any

from src.bootstrap.config_loader import load_config
from .panel_sample_intake import PanelSampleIntake
from .panel_classify import PanelClassify

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

_LOG_MAX_LINES = 200  # 内部保留上限，UI 显示最近内容


class MainWindow:
    """主窗口，管理 Tab 切换、进度条、日志区。"""

    def __init__(self, root: tk.Tk) -> None:
        """初始化主窗口布局。"""
        self._root = root
        self._install_callback_exception_hook()
        cfg = load_config()
        self._root.title(f"{cfg.app.app_name}")
        self._root.minsize(800, 560)

        self._build_notebook()
        self._build_progress_area()
        self._build_log_area()
        self.panel_intake = PanelSampleIntake(self.tab_intake, self)
        self.panel_classify = PanelClassify(self.tab_classify, self)

    # ── Tab ──────────────────────────────────────────────────────────────────

    def _install_callback_exception_hook(self) -> None:
        """让 Tk 按钮/事件回调异常进入运行日志。"""
        self._root.report_callback_exception = self._report_callback_exception

    def _report_callback_exception(
        self,
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: Any,
    ) -> None:
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.error("Tk 回调异常：\n%s", detail)
        try:
            messagebox.showerror("监小盒运行异常", detail)
        except Exception:
            logger.exception("显示 Tk 回调异常弹窗失败")

    def _build_notebook(self) -> None:
        """构建顶层 Notebook（2 个 Tab）。"""
        self._notebook = ttk.Notebook(self._root)
        self._notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=(8, 0))

        self.tab_classify = ttk.Frame(self._notebook)
        self.tab_intake = ttk.Frame(self._notebook)

        self._notebook.add(self.tab_classify, text="分类打标")
        self._notebook.add(self.tab_intake, text="样本入库")

    # ── 进度条 ────────────────────────────────────────────────────────────────

    def _build_progress_area(self) -> None:
        """构建双层进度条区域。"""
        frame = ttk.LabelFrame(self._root, text="进度")
        frame.pack(fill=tk.X, padx=8, pady=4)

        # 上层：文件进度
        row1 = ttk.Frame(frame)
        row1.pack(fill=tk.X, padx=4, pady=(4, 2))
        self._file_label = ttk.Label(row1, text="文件 0/0", width=12)
        self._file_label.pack(side=tk.LEFT)
        self._file_bar = ttk.Progressbar(row1, mode="determinate", maximum=100)
        self._file_bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

        # 下层：行级进度
        row2 = ttk.Frame(frame)
        row2.pack(fill=tk.X, padx=4, pady=(2, 4))
        self._row_label = ttk.Label(row2, text="行级 0%", width=12)
        self._row_label.pack(side=tk.LEFT)
        self._row_bar = ttk.Progressbar(row2, mode="determinate", maximum=100)
        self._row_bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

    # ── 日志区 ────────────────────────────────────────────────────────────────

    def _build_log_area(self) -> None:
        """构建 5 行滚动日志区（只读，可复制）。"""
        frame = ttk.LabelFrame(self._root, text="日志")
        frame.pack(fill=tk.X, padx=8, pady=(0, 8))

        self._log_text = tk.Text(
            frame,
            height=5,
            state=tk.DISABLED,
            wrap=tk.NONE,
            font=("Consolas", 9),
        )
        scrollbar_y = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self._log_text.yview)
        scrollbar_x = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=self._log_text.xview)
        self._log_text.configure(
            yscrollcommand=scrollbar_y.set,
            xscrollcommand=scrollbar_x.set,
        )
        scrollbar_y.pack(side=tk.RIGHT, fill=tk.Y)
        scrollbar_x.pack(side=tk.BOTTOM, fill=tk.X)
        self._log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    # ── 公共接口 ──────────────────────────────────────────────────────────────

    def append_log(self, message: str) -> None:
        """追加一行日志到滚动区。格式：[YYYY-MM-DD HH:MM:SS] - [文件名] - [状态/详情]"""
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] - {message}\n"
        self._log_text.configure(state=tk.NORMAL)
        self._log_text.insert(tk.END, line)
        # 超出上限时删除最旧行
        line_count = int(self._log_text.index(tk.END).split(".")[0]) - 1
        if line_count > _LOG_MAX_LINES:
            self._log_text.delete("1.0", f"{line_count - _LOG_MAX_LINES + 1}.0")
        self._log_text.configure(state=tk.DISABLED)
        self._log_text.see(tk.END)
        logger.info("UI日志: %s", message)

    def set_file_progress(self, current: int, total: int) -> None:
        """更新上层进度条：文件 current/total。"""
        self._file_label.configure(text=f"文件 {current}/{total}")
        pct = (current / total * 100) if total > 0 else 0
        self._file_bar["value"] = pct

    def set_row_progress(self, percent: float) -> None:
        """更新下层进度条：当前文件行级百分比 0.0~100.0。"""
        self._row_label.configure(text=f"行级 {percent:.1f}%")
        self._row_bar["value"] = percent

    def reset_progress(self) -> None:
        """重置双层进度条为初始状态。"""
        self._file_label.configure(text="文件 0/0")
        self._file_bar["value"] = 0
        self._row_label.configure(text="行级 0%")
        self._row_bar["value"] = 0

    def run(self) -> None:
        """启动主循环。"""
        self._root.mainloop()

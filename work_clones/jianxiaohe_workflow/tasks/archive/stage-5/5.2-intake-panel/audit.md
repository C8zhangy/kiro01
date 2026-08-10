# 审计报告：5.2-intake-panel 样本入库面板
> 审计员：codebuddy-glm-5.1 | 时间：2026-05-24 06:45:00
> 任务卡版本：5.2-intake-panel-v1 | 结论：CONDITIONAL_PASS | REJECT累计：1

## 1. 验收清单验证

| # | 验收标准 | 结果 | 证据 |
|---|---------|------|------|
| 1 | PanelSampleIntake 挂载到 MainWindow.tab_intake，Tab 可切换 | PASS | main_window.py:34 `self.panel_intake = PanelSampleIntake(self.tab_intake, self)`；测试 `test_main_window_mounts_intake_panel` |
| 2 | 点击"选择文件"可选择 .xlsx 文件，文件名显示在面板 | PASS | panel_sample_intake.py:121-138 `on_select_files()`，L137 更新 `_file_list_var` |
| 3 | 选择后点击"开始入库"弹出预览弹窗，显示工作表/行数/前3行 | PASS | `_confirm_file` → `show_preview_dialog`；intake_dialogs.py L9-25 显示元数据+前3行 |
| 4 | samples 表为空时面板顶部显示引导提示文本 | PASS | panel_sample_intake.py:107-119 `check_empty_guidance()`；测试 `test_empty_guidance_visible_then_hidden` |
| 5 | 打标结果文件入库时额外弹出确认弹窗 | PASS | panel_sample_intake.py:247 `if data.is_from_classify and not self.show_classify_source_confirm()` |
| 6 | 标签冲突时首次弹窗只能拒绝（无跳过选项） | PASS | intake_dialogs.py:180-187 `attempt==1` 时仅"拒绝入库"按钮；测试 `test_conflict_dialog_attempts` |
| 7 | 第二次触发冲突弹窗提供"跳过冲突行其余入库"选项 | PASS | intake_dialogs.py:188-191 `attempt==2` 时"跳过冲突行其余入库"+"取消"；测试确认 |
| 8 | 系统→人工覆盖场景弹出二次确认，显示具体行数 | PASS | intake_dialogs.py:82-91 `_overwrite_text` 显示行数；测试 `test_show_overwrite_confirm_displays_row_count` |
| 9 | 入库完成后显示小结：入库 N 行 / 跳过 N 行 / 冲突 N 行 | PASS | panel_sample_intake.py:178-183 `show_summary()`；测试 `test_start_intake_ingests_selected_xlsx` |
| 10 | 入库过程中日志输出到主窗口日志区 | PASS | panel_sample_intake.py:197-204 `_run_selected_files` 多次调用 `append_log` |
| 11 | 所有弹窗为模态（grab_set） | PASS | intake_dialogs.py:98 所有弹窗通过 `_modal_dialog` → `grab_set()` |

## 2. 接口一致性

| 接口 | 任务卡签名 | 实际签名 | 一致？ |
|------|-----------|---------|-------|
| `IntakePreviewInfo` | 7字段 | 7字段完全匹配 | YES |
| `IntakeSummary` | inserted/skipped/conflict | 完全匹配 | YES |
| `PanelSampleIntake.__init__` | (parent: ttk.Frame, main_window: "MainWindow") -> None | 匹配 | YES |
| `check_empty_guidance` | (conn: sqlite3.Connection) -> None | 匹配 | YES |
| `on_select_files` | () -> None | 匹配 | YES |
| `on_start_intake` | () -> None | 匹配 | YES |
| `show_preview_dialog` | (info: IntakePreviewInfo) -> bool | 匹配 | YES |
| `show_classify_source_confirm` | () -> bool | 匹配 | YES |
| `show_conflict_dialog` | (conflicts: list[dict], attempt: int) -> str | 匹配 | YES |
| `show_overwrite_confirm` | (need_confirm: list[dict]) -> bool | 匹配 | YES |
| `show_summary` | (summary: IntakeSummary) -> None | 匹配 | YES |

所有公共接口签名与任务卡完全一致。

## 3. 决策实现验证

| 决策 | 实现方式 | 符合？ |
|------|---------|-------|
| 面板结构：单类模式 | PanelSampleIntake 单类 | YES |
| 冲突弹窗状态机 attempt(1→2) | `_conflict_attempt` 计数器，`_resolve_conflicts` L256 | YES（见G-1） |
| 首次引导检测 SELECT COUNT(*) | L110 `conn.execute("SELECT COUNT(*) FROM samples")` | YES |
| 打标结果入库标识 is_from_classify | sample_intake_loader.py:37-50 文件名/目录关键词判断 | YES |
| 覆盖确认展示行数 | intake_dialogs.py:201-202 `_overwrite_text` 显示 `len(need_confirm)` | YES |

## 4. 代码质量

| 检查项 | 结果 |
|--------|------|
| 文件行数 ≤300 | panel_sample_intake.py=289 ✅ intake_dialogs.py=209 ✅ sample_intake_loader.py=112 ✅ sample_intake_mapper.py=283 ✅ |
| 函数行数 ≤50 | 全部通过，最大 _sample_row=42行 ✅ |
| 类型注解 | 所有公共方法完整注解 ✅ |
| docstring | 所有公共方法有 docstring ✅ |
| 裸 print | 无 ✅ |
| 吞异常 | 4处 except Exception 均有合理 fallback（初始化引导跳过、查询失败返回、连接失败弹窗提示、文件读取失败返回 None），均有 logger 记录 ✅ |
| 时间戳违规 | 无 ✅ |
| sys.path 操作 | `ensure_src_path()` 在 sample_intake_mapper.py:68-72，用于延迟导入，是既有模式 ✅ |

## 5. 测试质量

| 测试项 | 覆盖？ |
|--------|-------|
| 选择非 .xlsx 文件不触发入库流程 | ✅ test_select_non_xlsx_is_rejected |
| 空 samples 表时引导提示可见，有数据后不显示 | ✅ test_empty_guidance_visible_then_hidden |
| 预览弹窗取消后不执行入库 | ⚠️ 未直接测试（通过 monkeypatch show_preview_dialog=False 间接覆盖） |
| 打标结果入库确认弹窗取消后中止 | ⚠️ 未直接测试 |
| 冲突弹窗 attempt=1 无跳过按钮，attempt=2 出现跳过按钮 | ✅ test_conflict_dialog_attempts |
| 用户选 reject 后 attempt 重置 | ❌ 未测试；且实现与任务卡测试要点6不一致（见G-1） |
| need_confirm 为空时不弹覆盖确认 | ✅ _confirm_overwrite L270 `if not need_confirm: return False` |
| need_confirm 非空时弹窗显示正确行数 | ✅ test_show_overwrite_confirm_displays_row_count |
| 确认后调用 force_overwrite_human=True | ✅ test_process_file_force_overwrite_after_confirm |
| 入库小结数值与 IntakeResult 字段一致 | ⚠️ 测试验证了 skipped_conflict 映射，但 skipped/conflict 同值问题未覆盖 |
| 多文件选择后逐文件处理，进度条更新 | ✅ test_start_intake_ingests_selected_xlsx 检查 file_progress |

9 项测试全部 PASSED。

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| 修改 dedup_engine.py | ❌ 未修改 ✅ |
| 修改 repo_samples.py | ❌ 未修改 ✅ |
| 实现后台线程调度 | ❌ 未实现 ✅ |
| 新增文件是否合理 | intake_types.py（6行，兼容导出）、intake_dialogs.py（弹窗拆分）、sample_intake_loader.py（文件加载逻辑拆分）、sample_intake_mapper.py（行映射拆分）— 合理，保持主面板文件在300行以内 ✅ |

## 7. 问题清单

### 阻塞性（0）

无。

### 一般性（4）

- **G-1**：`_resolve_conflicts` 在 attempt=1 用户选 reject 时，`self._conflict_attempt = attempt`（L262），导致下次冲突从 attempt=2 开始。任务卡测试要点6要求"用户选 reject 后 attempt 重置（下次仍从 1 开始）"，但设计决策表说状态机 1→2。二者矛盾，当前实现遵循设计决策表（1→2），但与测试要点表述不一致。若按测试要点字面要求，L262 应改为 `self._conflict_attempt = 0`。
  - 文件：`panel_sample_intake.py:262`
  - 严重度：一般性（功能可运行，但与测试要点表述有偏差）

- **G-2**：`_summary_from_result` 将 `skipped` 和 `conflict` 都映射为 `result.skipped_conflict`（L288-289），导致用户看到的"跳过 N 行 / 冲突 N 行"永远相同。`IntakeResult` 仅提供 `skipped_conflict` 一个字段，UI 层无法区分"跳过总数"与"冲突导致跳过数"。展示上冗余但不误导。
  - 文件：`panel_sample_intake.py:287-288`
  - 严重度：一般性（展示冗余，数据本身无误）

- **G-3**：缺少对"预览弹窗取消后不执行入库"的直接测试用例。当前通过 `_process_file` 中 `show_preview_dialog` monkeypatch=False 间接覆盖，但无独立测试验证取消后 `_summary_var` 不变/日志不输出"完成"。
  - 文件：`tests/test_panel_sample_intake.py`
  - 严重度：一般性（逻辑正确，测试覆盖可更完善）

- **G-4**：缺少对"打标结果入库确认弹窗取消后中止"的直接测试用例。`show_classify_source_confirm` 返回 False 时应中止流程，目前仅在 `test_process_file_force_overwrite_after_confirm` 中 monkeypatch 为 True 跳过，未验证 False 分支。
  - 文件：`tests/test_panel_sample_intake.py`
  - 严重度：一般性（逻辑正确，测试覆盖可更完善）

### 改进建议

- G-2 场景：若后续 IntakeResult 新增 `skipped_blank` 等字段，`IntakeSummary.skipped` 应与之对应，避免 skipped/conflict 永远同值。

## 8. 结论

**CONDITIONAL_PASS**

- 阻塞性问题：0
- 一般性问题：4（G-1 冲突attempt重置偏差、G-2 跳过/冲突同值展示、G-3/G-4 测试覆盖不足）
- 一般性>2，按规则 CONDITIONAL_PASS
- REJECT 累计：1

## 9. 修复建议

不适用（非 REJECT）。

CONDITIONAL_PASS 要求：
1. commit + 下一步
2. PROGRESS.md 追加技术债务：G-1（冲突 attempt 重置策略需与测试要点对齐）、G-2（跳过/冲突展示同值需优化）

CONDITIONAL_PASS

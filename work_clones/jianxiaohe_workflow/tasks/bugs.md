# BUG 清单

> 格式：每个 BUG 一个 ## 标题，包含现象、复现步骤、优先级
> 状态标记：待修/修复中/已修复

## BUG-001 [已修复]
- 现象：EXE文件已生成，双击后无任何反应（无窗口、无报错、无进程），程序静默崩溃
- 复现步骤：双击 dist/ 下生成的 .exe 文件 → 无任何界面或提示出现
- 优先级：高
- 补充：排他互斥锁(mutex_guard.py)已实现，但程序在入口就崩溃未到mutex逻辑。需要：1) 排查入口崩溃原因（可能是import失败、路径问题、缺少依赖等）；2) 在入口最外层加 try/except 并弹窗显示异常信息，确保用户能看到错误；3) 确认多开拦截功能正常工作（已运行时再次双击应弹窗提示"监小盒程序已在运行"）


## BUG-002 [已修复]
- 现象：EXE双击后仍无任何反应，BUG-001的try/except弹窗也未出现，说明程序在更早阶段就崩溃了（可能是PyInstaller解包阶段或Python解释器初始化阶段）
- 复现步骤：双击 dist/监小盒.exe → 无任何界面、无弹窗、无进程
- 优先级：高
- 补充：需要在app_entry_main.py中加入最早期的文件日志记录（不依赖任何第三方库），在程序生命周期的每个关键步骤写入日志文件（如exe同目录/startup.log），包括：1) Python解释器启动成功；2) `__name__ == "__main__"` 进入；3) 各import是否成功；4) mutex获取状态；5) config加载状态；6) 异常完整traceback。这样即使弹窗无法显示，也能通过日志文件定位问题。日志路径应使用exe所在目录（sys.executable的父目录），确保PyInstaller打包后路径正确。


## BUG-003 [已修复]
- 现象：EXE启动后日志显示所有步骤正常完成（import成功、mutex成功、config成功、应用就绪），但随即main退出，程序没有保持运行，无GUI窗口出现
- 复现步骤：双击 dist/监小盒.exe → startup.log显示"应用就绪"后立刻"main退出"，无任何窗口
- 优先级：高
- startup.log内容：
  ```
  2026-05-24 09:29:02 | 解释器启动
  2026-05-24 09:29:02 | main进入
  2026-05-24 09:29:02 | import logging：成功
  2026-05-24 09:29:02 | import bootstrap.config_loader.load_config：成功
  2026-05-24 09:29:02 | import bootstrap.mutex_guard.ensure_single_instance：成功
  2026-05-24 09:29:02 | mutex状态：获取成功
  2026-05-24 09:29:02 | config加载：成功 app_name=监小盒
  2026-05-24 09:29:02 | logging配置：成功
  2026-05-24 09:29:02 | 应用就绪
  2026-05-24 09:29:02 | main退出
  ```
- 分析：程序初始化全部成功，但main()函数在"应用就绪"后没有启动GUI主循环就直接返回了。当前main()只做了初始化就结束，缺少UI启动代码。
- 补充：需要在main()中初始化完成后启动GUI主窗口（项目使用tkinter，参考src/ui/目录下的窗口模块）。main()应该调用UI入口并进入mainloop保持程序运行。注意检查src/ui/目录中是否有main_window.py或类似模块，如果有则import并启动；如果没有则创建一个最简的主窗口（标题"监小盒"、托盘图标用pystray）作为占位，确保程序不会立刻退出。


## BUG-004 [已修复]
- 现象：程序运行过程中缺乏完整的操作日志，无法定位用户交互和程序逻辑问题
- 复现步骤：运行程序后执行各种操作，无法从日志中了解程序运行全貌
- 优先级：中
- 补充：需要在程序运行全生命周期中增加详细的日志记录，覆盖以下场景：
  1. **UI交互日志**：用户每次点击按钮、菜单项、托盘图标操作时记录（如"用户点击[开始监控]按钮"、"用户右键托盘选择[退出]"）
  2. **弹窗日志**：每个弹窗弹出时记录弹窗类型和内容（如"弹窗[信息]：监控已开始"、"弹窗[错误]：文件读取失败"）
  3. **业务逻辑日志**：关键业务步骤（如文件读取开始/完成/失败、数据处理进度、定时任务触发等）
  4. **状态变化日志**：程序状态变化（如"状态：空闲→监控中"、"窗口：显示→最小化到托盘"）
  5. **异常日志**：所有 try/except 捕获的异常都要记录完整traceback
  日志使用项目已有的 logging_center 模块（bootstrap/logging_center.py），日志文件写入 data_dir/00 运行日志/ 目录。每条日志包含时间戳、模块名、级别、具体操作描述。确保日志不影响性能（使用已有的异步队列日志机制）。
  实现方式：在 src/ui/ 的窗口模块中，给所有按钮回调、菜单回调、事件处理器的入口加 LOGGER.info() 调用；在所有 messagebox/弹窗调用前加 LOGGER.info() 记录弹窗内容。


## BUG-005 [已修复]
- 现象：程序运行后日志文件（data/00 运行日志/）无任何运行时记录，只有 startup.log 有启动过程记录。用户操作（点击按钮、选择文件、弹窗提示）均无日志输出到文件
- 复现步骤：
  1. 双击 监小盒.exe 启动
  2. 在"样本入库"页面点击[选择文件]、[开始入库]
  3. 触发弹窗"无法连接数据库"
  4. 检查 data/00 运行日志/ 目录 → 无日志文件生成
  5. 检查 startup.log → 只记录到"应用就绪"，之后无任何操作记录
- 优先级：高
- 根因分析：
  app_entry_main.py 中只调用了 `logging.basicConfig()`（输出到 stderr/控制台），**从未调用** `bootstrap/logging_center.py` 的 `init_logging(data_dir, log_level)` 函数。
  logging_center.py 提供了完善的队列异步日志 + 按日滚动文件 handler（写入 `{data_dir}/00 运行日志/System_Log_YYYYMMDD.txt`），但未在启动流程中接入。
  UI 模块（main_window.py、panel_sample_intake.py、panel_classify.py、tray_icon.py）已经有大量 LOGGER.info() 埋点，日志内容不缺，只是 handler 没挂载导致全部丢失。
- 修复方案：
  在 app_entry_main.py 的 main() 函数中，将 `logging.basicConfig(...)` 替换为调用 `from bootstrap.logging_center import init_logging`，然后执行 `init_logging(data_dir=Path(config.app.data_dir), log_level=config.app.log_level)`。
  具体位置：在 config 加载成功之后、"应用就绪"日志之前。
  同时保留 startup.log 的早期写入逻辑（因为 init_logging 依赖 config，而 startup.log 在 config 之前就开始记录）。


## BUG-006 [已修复]
- 现象：BUG-005 的 init_logging 调用已加入 app_entry_main.py，但 EXE 打包后运行仍然在 exe 同级目录看不到 data/00 运行日志/ 目录和日志文件。日志被写到了 PyInstaller 临时解压目录中，程序退出后随临时目录一起被清理
- 复现步骤：
  1. 打包成 exe 后双击运行
  2. 操作程序后退出
  3. 检查 exe 同级目录 → 无 data/ 目录
  4. startup.log 正常（因为它用 sys.executable 定位路径）
- 优先级：高
- 根因分析：
  `src/bootstrap/config_loader.py` 的 `_resolve_config_dir(None)` 使用 `Path(__file__).resolve().parents[2]` 确定项目根目录。
  PyInstaller 单体 exe 模式下 `__file__` 指向临时解压目录 `sys._MEIPASS`（如 `C:\Users\xxx\AppData\Local\Temp\_MEIxxxxx\bootstrap\config_loader.py`），
  `parents[2]` 解析为临时目录或其上层，而不是 exe 所在目录。
  导致 `config.app.data_dir`（相对路径 "data"）被拼接到临时目录下，日志文件写到临时目录里，退出即丢失。
  注意：项目中已有 `src/bootstrap/resource_path.py` 正确处理了 frozen 模式（用 `getattr(sys, "_MEIPASS", ...)`），但 `config_loader.py` 没有使用这个模式。
- 修复方案：
  修改 `src/bootstrap/config_loader.py` 的 `_resolve_config_dir` 函数。在 PyInstaller frozen 模式下使用 `sys.executable` 的父目录作为根目录：
  ```python
  import sys  # 在文件顶部添加（如果还没有的话）

  def _resolve_config_dir(config_dir: Path | None) -> Path:
      if config_dir is None:
          if getattr(sys, "frozen", False):
              return Path(sys.executable).parent
          return Path(__file__).resolve().parents[2]
      return Path(config_dir).expanduser().resolve()
  ```
  只改这一个函数（3行变4行），文件顶部加 `import sys`。
  改完后：exe 模式下 config_dir = exe所在目录，data_dir = exe所在目录/data，日志写入 dist/data/00 运行日志/。
  开发模式（python直接运行）行为不变。





## BUG-007 [已修复]
- 现象：点击[开始入库]按钮弹窗"无法连接数据库"，日志报 `AttributeError: 'LoadedConfig' object has no attribute 'storage'`
- 根因：`panel_sample_intake.py` 第105行 `cfg.storage.db_path` 引用了不存在的配置属性。LoadedConfig 只有 app 和 settings 两个字段
- 修复：改为 `cfg.app.data_dir / "jianxiaohe.db"`（与测试代码和项目约定一致）
- 改动文件：src/ui/panel_sample_intake.py（1行）


## BUG-008 [已修复]
- 现象："分类打标"tab 页面空白，没有任何控件
- 根因：`main_window.py` 创建了 `tab_classify` Frame 并添加到 Notebook，但从未实例化 `PanelClassify` 面板
- 修复：在 `MainWindow.__init__` 中添加 `self.panel_classify = PanelClassify(self.tab_classify, self)` 并导入 PanelClassify
- 改动文件：src/ui/main_window.py（2行）


## BUG-009 [已修复]
- 现象：多 sheet Excel 文件（如"01 黄晋第一批银行交易明细.xlsx"含多个银行 sheet）入库时报 `MultipleTargetSheetError`
- 根因：`sheet_identifier.py` 的 `identify_target_sheet` 在 SAMPLE_IMPORT 模式下发现多个含 `*交易类型` 的 sheet 就直接抛异常
- 修复：
  1. 新增 `identify_all_target_sheets()` 返回所有匹配 sheet 的列表
  2. `sample_intake_loader._prepare_workbook` 改为遍历所有目标 sheet，合并行数据
  3. 原 `identify_target_sheet` 保持向后兼容（多 sheet 时取第一个）
- 改动文件：src/io_layer/sheet_identifier.py, src/ui/sample_intake_loader.py


## BUG-010 [已修复]
- 现象：点击"分类打标"页面的[开始打标]按钮后，日志只显示"开始打标（桩）"，无实际打标处理，文件未被写入分类结果
- 复现步骤：
  1. 在"样本入库"成功入库样本数据
  2. 切换到"分类打标"页面，选择待标注的 Excel 文件
  3. 点击[开始打标] → 无任何处理，UI 进度不动，日志只有一行桩日志
- 优先级：高（核心功能缺失）
- 根因分析：
  `src/ui/panel_classify.py` 的 `on_start()` 方法是桩函数（只记日志就返回），未对接已实现的后端模块。
  后端模块已全部就绪：
  - `src/decision/decision_pipeline.py` → `run_classify_pipeline(conn, rows, ...)` 核心打标逻辑
  - `src/pipeline/task_orchestrator.py` → `TaskOrchestrator` 后台任务管理（队列、进度回调、取消）
  - `src/pipeline/progress_bus.py` → `ProgressBus` 进度事件总线
  - `src/io_layer/sidecar_xlsx_writer.py` → 边车 xlsx 输出
  - `src/io_layer/sheet_identifier.py` → `identify_all_target_sheets` 工作表定位
  - `src/io_layer/column_identifier.py` → 列锚定
  - `src/feature/` → 特征工程
  - `src/retrieve/` → BM25/实体/周期检索通道
  步骤 6.1（Pipeline串联）已实现 pipeline 逻辑但遗漏了"接到 UI 按钮"这一步。
- 修复方案：
  在 `src/ui/panel_classify.py` 的 `on_start()` 中：
  1. 读取用户已选文件（`self._selected_files`）
  2. 打开数据库连接（复用 `cfg.app.data_dir / "jianxiaohe.db"`）
  3. 对每个文件：调用 sheet_identifier 识别目标 sheet → column_identifier 列锚定 → 提取行数据
  4. 使用 `TaskOrchestrator` 启动后台线程，调用 `run_classify_pipeline` 执行打标
  5. 通过 `ProgressBus` 接收进度事件，更新 UI 进度条和日志区
  6. 完成后调用 `write_sidecar_xlsx` 输出结果文件
  7. 激活"打开结果文件"按钮，显示任务小结
  8. 取消按钮接入 `TaskOrchestrator.cancel()` 实现强中止
  注意：打标是 CPU 密集操作，必须在后台线程运行（不能阻塞 tkinter mainloop）。使用已有的 `TaskOrchestrator._run_queue` 机制。
  参考已有代码：`src/pipeline/task_orchestrator.py` 的接口，`tests/test_decision_pipeline.py` 的调用方式。


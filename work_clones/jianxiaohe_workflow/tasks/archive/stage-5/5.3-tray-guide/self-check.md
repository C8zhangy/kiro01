# 自检报告：5.3-tray-guide 系统托盘与首启引导
> 执行者：codex | 时间：2026-05-24 06:08:24 | 任务卡版本：5.3-tray-guide-v1 | 测试：PASSED

## 1. 文件变更清单
- `pyproject.toml`：新增项目运行时依赖声明 `pystray>=1.0`、`Pillow>=9.0`
- `src/ui/tray_icon.py`：新建
- `src/ui/first_run_guide.py`：新建；`show_guide_dialog` 支持传入 `conn` 并在弹窗关闭后写入 `first_run_done`
- `tests/test_tray_guide.py`：新建；修复 fake `pystray` 在导入前注入，补充弹窗关闭后标记校验
- `tasks/5.3-tray-guide/self-check.md、status.md、status.json`：修改

## 2. 本轮审计修复
- B1：确认 `.venv` 中已安装 `pystray 0.19.5` 与 `Pillow 12.2.0`，托盘模块导入不再因缺依赖失败。
- B2：在 `pyproject.toml` 补充 `[project]` 依赖声明，记录新增运行时依赖。
- N1：测试在导入 `src.ui.tray_icon` 前注入 fake `pystray` 模块，避免 import 阶段 monkeypatch 过晚。
- N2：`show_guide_dialog(parent, conn=None)` 传入连接时在模态弹窗关闭后调用 `mark_first_run_done(conn)`。
- G1：为 `_resolve_tk_dispatcher`、`_find_tk_root`、`_extract_tk_root` 补充简要 docstring，说明 Tk 主线程分发器和 root 解析用途。

## 3. 测试与检查
- `.\.venv\Scripts\python.exe -m pytest tests\test_tray_guide.py -q`：7 passed
- `.\.venv\Scripts\python.exe -m pytest tests -q`：255 passed, 6 subtests passed
- 文件行数检查：`tray_icon.py` 139 行，`first_run_guide.py` 57 行，`test_tray_guide.py` 237 行，均 ≤300
- 函数行数检查：最大函数为 `test_tray_callback_dispatches_to_tk_root` 23 行，均 ≤50 行
- `.\.venv\Scripts\python.exe -m pytest -q`：收集 `tasks/archive/stage-3/3.1-bm25/test_bm25_retriever.py` 时因归档旧测试缺少 `retrieve` 模块中断，非本任务修改范围

## 4. 偏离声明
无

## 5. 已知问题
根目录全量 pytest 会收集归档目录旧测试并报 `ModuleNotFoundError: No module named 'retrieve'`；主测试目录 `tests/` 已全绿。

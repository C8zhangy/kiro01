# 自检报告：1.2 路径工具与数据目录初始化

> 执行者：executor-window
> 完成时间：2026-05-18 18:28:03
> 任务卡版本：1.2-v1

## 1. 实现产物

| 文件 | 行数 | 说明 |
|------|------|------|
| src/utils/paths.py | 95 | 路径工具函数与模块常量 |
| tests/unit/test_paths.py | 93 | 路径工具单元测试 |
| docs/code-map.md | 31 | 同步记录新增模块职责 |
| tasks/1.2-paths/status.md | 7 | 执行状态记录 |

## 2. 验收清单逐条勾选

- [x] `src/utils/paths.py` 存在，包含 6 个公共函数 + 3 个常量
- [x] 所有公共函数有类型注解 + docstring
- [x] `to_long_path('C:\\foo')` 返回 `'\\\\?\\C:\\foo'`
- [x] `to_long_path('\\\\server\\share\\file')` 返回 `'\\\\?\\UNC\\server\\share\\file'`
- [x] `to_long_path` 对已带 `\\?\` 前缀的路径不重复添加
- [x] `to_long_path('')` 抛 `ValueError`
- [x] `to_long_path` 对相对路径先转绝对再加前缀
- [x] `get_app_data_dir()` 返回的目录实际存在
- [x] `get_log_dir()` 返回的目录实际存在
- [x] `get_config_path()` 返回路径以 `config/app.toml` 结尾，且 config/ 目录存在
- [x] `get_state_path()` 返回路径以 `sync_state.json` 结尾
- [x] `normalize_path` 能去掉 `\\?\` 前缀并返回绝对路径
- [x] `tests/unit/test_paths.py` 存在且 `pytest tests/unit/test_paths.py -v` 全绿
- [x] 文件 ≤ 300 行

## 3. 测试结果

指定验证命令：

```text
cmd: pytest tests/unit/test_paths.py -v
exit code: 0
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0 -- C:\Users\Administrator\Miniconda3\python.exe
cachedir: .pytest_cache
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
plugins: anyio-4.12.1
collecting ... collected 11 items

tests/unit/test_paths.py::test_constants PASSED                          [  9%]
tests/unit/test_paths.py::test_long_path_basic PASSED                    [ 18%]
tests/unit/test_paths.py::test_long_path_unc PASSED                      [ 27%]
tests/unit/test_paths.py::test_long_path_idempotent PASSED               [ 36%]
tests/unit/test_paths.py::test_long_path_empty_raises PASSED             [ 45%]
tests/unit/test_paths.py::test_long_path_relative PASSED                 [ 54%]
tests/unit/test_paths.py::test_app_data_dir_created PASSED               [ 63%]
tests/unit/test_paths.py::test_log_dir_created PASSED                    [ 72%]
tests/unit/test_paths.py::test_config_path PASSED                        [ 81%]
tests/unit/test_paths.py::test_state_path PASSED                         [ 90%]
tests/unit/test_paths.py::test_normalize_strips_prefix PASSED            [100%]

============================= 11 passed in 0.29s ==============================
```

全量测试：

```text
cmd: pytest
exit code: 0
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.12.1
collected 11 items

tests\unit\test_paths.py ...........                                     [100%]

============================= 11 passed in 0.27s ==============================
```

## 4. 关键决策实现说明

- `to_long_path` 使用 `os.fspath` 接收 `str | Path`，用 `os.path.abspath` 将相对路径转为绝对路径，再按普通路径或 UNC 路径添加长路径前缀。
- `get_app_data_dir` 优先读取 `APPDATA`，缺失时回退到 `Path.home() / "AppData" / "Roaming"`，并创建 `镜合` 数据目录。
- `get_config_path` 只创建 `config/` 目录并返回 `app.toml` 路径，不创建配置文件本身。
- `get_state_path` 只返回 `sync_state.json` 路径，不创建状态文件。
- 单元测试使用 `monkeypatch` 将 `APPDATA` 指向 `tmp_path`，避免污染真实用户数据目录。

## 5. 偏离任务卡的地方

无。

## 6. 自查清单

- [x] 文件均小于 300 行
- [x] 函数均小于 50 行
- [x] 公共函数均有类型注解和 docstring
- [x] 无裸 `print`
- [x] 无吞异常逻辑，目录创建失败会自然抛出 `OSError`
- [x] 本步骤未新增日志代码
- [x] 本步骤不涉及原子写文件逻辑
- [x] 文档时间戳精确到秒
- [x] 已更新 `docs/code-map.md`

## 7. 已知问题与遗留

无。

## 8. 提交清单

待审计通过后执行：

```powershell
git add src/utils/paths.py tests/unit/test_paths.py docs/code-map.md tasks/1.2-paths/status.md tasks/1.2-paths/self-check.md PROGRESS.md
git commit -m "feat: add path utilities"
```

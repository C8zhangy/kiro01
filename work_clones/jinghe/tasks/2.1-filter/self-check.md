# 自检报告：2.1 排除过滤器

> 执行者：executor-window
> 完成时间：2026-05-18 19:51:15
> 任务卡版本：2.1-v1

## 1. 实现产物

| 文件 | 行数 | 说明 |
|------|------|------|
| `src/core/filter.py` | 68 | 新增 `ExcludeFilter`，实现文件模式、目录模式、大小写不敏感匹配与模式热更新 |
| `tests/unit/test_filter.py` | 72 | 新增排除过滤器单元测试 |
| `docs/code-map.md` | 已更新 | 记录新增 `core.filter` 模块职责 |

## 2. 验收清单逐条勾选

- [x] `src/core/filter.py` 存在，包含 `ExcludeFilter` 类（3 个方法）
- [x] 所有公共方法有类型注解 + docstring
- [x] `*.tmp` 匹配 `foo.tmp`，不匹配 `foo.tmpx`
- [x] `*.tmp` 不匹配子目录名为 tmp 的情况（如 `tmp/file.txt`）
- [x] `node_modules/` 匹配路径中含 `node_modules` 段的所有文件
- [x] `~$*` 匹配 `~$report.docx`
- [x] `Thumbs.db` 大小写不敏感匹配 `THUMBS.DB`、`thumbs.db`
- [x] file_path 不在 root 下时返回 False
- [x] 空 patterns 列表时所有文件都不排除
- [x] `update_patterns` 后新模式立即生效
- [x] 文件 ≤ 300 行，方法 ≤ 50 行
- [x] 无裸 print
- [x] `tests/unit/test_filter.py` 存在且 `pytest tests/unit/test_filter.py -v` 全绿

## 3. 测试结果

指定命令：

```text
pytest tests\unit\test_filter.py -v
```

完整输出：

```text
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0 -- C:\Users\Administrator\Miniconda3\python.exe
cachedir: .pytest_cache
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
plugins: anyio-4.12.1
collecting ... collected 9 items

tests/unit/test_filter.py::test_simple_glob PASSED                       [ 11%]
tests/unit/test_filter.py::test_file_pattern_does_not_match_directory_name PASSED [ 22%]
tests/unit/test_filter.py::test_directory_pattern PASSED                 [ 33%]
tests/unit/test_filter.py::test_case_insensitive PASSED                  [ 44%]
tests/unit/test_filter.py::test_office_temp PASSED                       [ 55%]
tests/unit/test_filter.py::test_empty_patterns PASSED                    [ 66%]
tests/unit/test_filter.py::test_path_outside_root PASSED                 [ 77%]
tests/unit/test_filter.py::test_update_patterns PASSED                   [ 88%]
tests/unit/test_filter.py::test_pycache_pattern PASSED                   [100%]

============================== 9 passed in 0.08s ==============================
```

补充全量验证：

```text
python -m pytest -v
60 passed in 2.01s
```

全量测试结束后的 pytest atexit 清理阶段出现 `PermissionError: [WinError 5]` 临时目录清理提示，但测试进程退出码为 0，所有测试均已通过。

## 4. 关键决策实现说明

- `src/core/filter.py`：`update_patterns()` 将模式预处理为 `_file_patterns` 与 `_dir_patterns` 两组，统一替换 `\` 为 `/` 并转小写。
- `src/core/filter.py`：`is_excluded()` 使用 `file_path.relative_to(root)` 计算相对路径，捕获 `ValueError` 返回 False。
- `src/core/filter.py`：目录模式使用相对路径各段逐段 `fnmatchcase`，文件模式只对 basename `fnmatchcase`。

## 5. 偏离任务卡的地方

无。

## 6. 自查清单

- [x] 文件 ≤ 300 行：`filter.py` 68 行
- [x] 方法 ≤ 50 行：最长方法 `is_excluded` 21 行
- [x] 公共方法类型注解完整
- [x] 公共方法 docstring 完整
- [x] 无裸 print
- [x] 未吞异常：仅按任务卡约定处理 `relative_to` 的 `ValueError`
- [x] 无文件写入逻辑，不涉及原子写入
- [x] 无时间戳生成逻辑，不涉及 `now_str()`
- [x] 已按新增模块要求更新 `docs/code-map.md`

## 7. 已知问题与遗留

无实现遗留。环境备注：`.venv\Scripts\python.exe -m pytest` 缺少 pytest，因此使用系统 Python/pytest 执行验证。

## 8. 提交清单

待审计通过后执行：

```bash
git add src/core/filter.py tests/unit/test_filter.py docs/code-map.md tasks/2.1-filter/status.md tasks/2.1-filter/self-check.md PROGRESS.md
git commit -m "Implement exclude filter"
```

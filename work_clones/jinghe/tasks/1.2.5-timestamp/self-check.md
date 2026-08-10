# 自检报告：1.2.5 时间戳工具

> 执行者：executor-window
> 完成时间：2026-05-18 18:56:40
> 任务卡版本：1.2.5-v1

## 1. 实现产物

| 文件 | 行数 | 说明 |
|------|------|------|
| src/utils/timestamp.py | 60 | 时间戳工具函数与模块常量 |
| tests/unit/test_timestamp.py | 72 | 时间戳工具单元测试 |
| docs/code-map.md | 32 | 同步记录新增模块职责 |
| tasks/1.2.5-timestamp/status.md | 7 | 执行状态记录 |

## 2. 验收清单逐条勾选

- [x] `src/utils/timestamp.py` 存在，包含 4 个公共函数 + 2 个常量
- [x] 所有公共函数有类型注解 + docstring
- [x] `now_str()` 返回格式严格匹配 `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$`
- [x] 连续两次调用 `now_str()` 间隔 1 秒，结果不同
- [x] `from_epoch(0)` 返回本地时间格式字符串（东八区为 `1970-01-01 08:00:00`）
- [x] `from_epoch(-1)` 抛 `ValueError`
- [x] `filename_stamp()` 返回格式匹配 `^\d{8}_\d{6}$`
- [x] `parse_str(now_str())` 不抛异常，返回 datetime 对象
- [x] `parse_str("bad")` 抛 `ValueError`
- [x] `parse_str(now_str()).strftime(TS_FORMAT) == now_str()` 在同一秒内成立
- [x] 文件 ≤ 300 行，函数 ≤ 50 行
- [x] 无裸 print
- [x] `tests/unit/test_timestamp.py` 存在且 `pytest tests/unit/test_timestamp.py -v` 全绿

## 3. 测试结果

指定验证命令：

```text
cmd: pytest tests/unit/test_timestamp.py -v
exit code: 0
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0 -- C:\Users\Administrator\Miniconda3\python.exe
cachedir: .pytest_cache
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
plugins: anyio-4.12.1
collecting ... collected 10 items

tests/unit/test_timestamp.py::test_constants PASSED                      [ 10%]
tests/unit/test_timestamp.py::test_now_str_format PASSED                 [ 20%]
tests/unit/test_timestamp.py::test_now_str_changes_after_one_second PASSED [ 30%]
tests/unit/test_timestamp.py::test_from_epoch_known PASSED               [ 40%]
tests/unit/test_timestamp.py::test_from_epoch_zero_format PASSED         [ 50%]
tests/unit/test_timestamp.py::test_from_epoch_negative PASSED            [ 60%]
tests/unit/test_timestamp.py::test_filename_stamp_format PASSED          [ 70%]
tests/unit/test_timestamp.py::test_parse_returns_datetime PASSED         [ 80%]
tests/unit/test_timestamp.py::test_roundtrip PASSED                      [ 90%]
tests/unit/test_timestamp.py::test_parse_bad_input PASSED                [100%]

============================= 10 passed in 1.22s ==============================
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
collected 21 items

tests\unit\test_paths.py ...........                                     [ 52%]
tests\unit\test_timestamp.py ..........                                  [100%]

============================= 21 passed in 1.33s ==============================
```

说明：一次全量 pytest 退出时，pytest 清理系统临时目录 `C:\Users\Administrator\AppData\Local\Temp\pytest-of-Administrator\pytest-current` 触发了被忽略的 `PermissionError` atexit 噪声；测试进程返回码为 0，所有测试已通过。

## 4. 关键决策实现说明

- `TS_FORMAT` 和 `TS_FORMAT_FILENAME` 作为模块级常量导出，所有函数复用常量格式化。
- `now_str()` 使用本地时间 `datetime.now()`，输出精确到秒的标准字符串。
- `from_epoch()` 先拦截负数并抛 `ValueError("时间戳不能为负数")`，非负时间戳交给 `datetime.fromtimestamp()` 使用本地时间转换。
- `filename_stamp()` 生成不含空格和冒号的 Windows 文件名安全时间戳。
- `parse_str()` 直接使用 `datetime.strptime()`，格式错误时自然抛出 `ValueError`。

## 5. 偏离任务卡的地方

无。

## 6. 自查清单

- [x] 文件均小于 300 行
- [x] 函数均小于 50 行
- [x] 公共函数均有类型注解和 docstring
- [x] 无裸 `print`
- [x] 未吞异常，`parse_str` 和超范围 `from_epoch` 保持标准异常上抛
- [x] 本步骤未新增日志代码
- [x] 本步骤不涉及原子写文件逻辑
- [x] 文档时间戳精确到秒
- [x] 已更新 `docs/code-map.md`

## 7. 已知问题与遗留

- 全量 pytest 在系统临时目录清理阶段出现过被忽略的权限噪声，但返回码为 0，测试全部通过。该问题与本步骤功能无关。

## 8. 提交清单

待审计通过后执行：

```powershell
git add src/utils/timestamp.py tests/unit/test_timestamp.py docs/code-map.md tasks/1.2.5-timestamp/status.md tasks/1.2.5-timestamp/self-check.md PROGRESS.md
git commit -m "feat: add timestamp utilities"
```

# 自检报告：1.4 双日志系统

> 执行者：executor-window
> 完成时间：2026-05-18 19:27:31
> 任务卡版本：1.4-v1

## 1. 实现产物

| 文件 | 行数 | 说明 |
|------|------|------|
| src/logger.py | 102 | 双通道日志初始化与 logger 获取函数 |
| tests/unit/test_logger.py | 117 | 双日志系统单元测试 |
| docs/code-map.md | 34 | 同步记录新增模块职责 |
| tasks/1.4-logger/status.md | 7 | 执行状态记录 |

## 2. 验收清单逐条勾选

- [x] `src/logger.py` 存在，包含 3 个公共函数 + 4 个常量
- [x] 所有公共函数有类型注解 + docstring
- [x] `setup_logging("INFO")` 后 `app.log` 文件被创建在正确目录
- [x] `get_app_logger("test").info("hello")` 写入 `app.log`，格式为 `时间 | test | INFO | hello`
- [x] `get_sync_logger().info("synced")` 写入 `sync.log`，**不**出现在 `app.log`
- [x] 中文消息写入无乱码（utf-8）
- [x] `setup_logging` 重复调用不重复添加 handler
- [x] DEBUG 级别下控制台有输出
- [x] FileHandler 使用 `encoding="utf-8"`
- [x] FileHandler 使用 `delay=True`
- [x] 文件 ≤ 300 行，函数 ≤ 50 行
- [x] 无裸 print
- [x] `tests/unit/test_logger.py` 存在且 `pytest tests/unit/test_logger.py -v` 全绿

## 3. 测试结果

指定验证命令：

```text
cmd: pytest tests/unit/test_logger.py -v
exit code: 0
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0 -- C:\Users\Administrator\Miniconda3\python.exe
cachedir: .pytest_cache
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
plugins: anyio-4.12.1
collecting ... collected 10 items

tests/unit/test_logger.py::test_constants PASSED                         [ 10%]
tests/unit/test_logger.py::test_setup_creates_log_files PASSED           [ 20%]
tests/unit/test_logger.py::test_app_log_written PASSED                   [ 30%]
tests/unit/test_logger.py::test_sync_log_isolation PASSED                [ 40%]
tests/unit/test_logger.py::test_chinese_support PASSED                   [ 50%]
tests/unit/test_logger.py::test_setup_idempotent PASSED                  [ 60%]
tests/unit/test_logger.py::test_log_format PASSED                        [ 70%]
tests/unit/test_logger.py::test_debug_console PASSED                     [ 80%]
tests/unit/test_logger.py::test_file_handlers_use_utf8_and_delay PASSED  [ 90%]
tests/unit/test_logger.py::test_sync_logger_does_not_propagate PASSED    [100%]

============================= 10 passed in 0.90s ==============================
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
collected 41 items

tests\unit\test_config.py ..........                                     [ 24%]
tests\unit\test_logger.py ..........                                     [ 48%]
tests\unit\test_paths.py ...........                                     [ 75%]
tests\unit\test_timestamp.py ..........                                  [100%]

============================= 41 passed in 7.19s ==============================
```

说明：pytest 返回码为 0；当前机器的全局 pytest 在退出清理系统临时目录时仍会输出被忽略的 `PermissionError` atexit 噪声，测试结果不受影响。

## 4. 关键决策实现说明

- `setup_logging()` 创建 `app.log` 与 `sync.log` 两个文件，并分别配置根 logger 与 `sync` logger。
- 运行日志使用根 logger 的 `RotatingFileHandler`；业务日志使用 `logging.getLogger("sync")`，并设置 `propagate = False`，避免业务日志回流到 `app.log`。
- File handler 使用 `encoding="utf-8"` 和 `delay=True`，轮转参数为 `MAX_BYTES = 10 * 1024 * 1024`、`BACKUP_COUNT = 5`。
- 为满足“setup 后文件存在”与“handler delay=True”两个要求，初始化时先 `touch()` 日志文件，再创建延迟打开的 handler。
- 使用内部 marker 标记本模块添加的 handler，重复调用 `setup_logging()` 时不会重复添加 handler。
- DEBUG 级别时额外添加 `StreamHandler(sys.stderr)`，格式与文件日志一致。

## 5. 偏离任务卡的地方

无。

## 6. 自查清单

- [x] 文件均小于 300 行
- [x] 函数均小于 50 行
- [x] 公共函数均有类型注解和 docstring
- [x] 无裸 `print`
- [x] `setup_logging()` 日志目录创建失败时让 `OSError` 自然上抛
- [x] 日志格式符合 `YYYY-MM-DD HH:MM:SS | 模块名 | 级别 | 消息`
- [x] 本步骤不涉及业务数据原子写文件
- [x] 本步骤未直接调用 `datetime.now().strftime()`
- [x] 文档时间戳精确到秒
- [x] 已更新 `docs/code-map.md`

## 7. 已知问题与遗留

- 当前机器 pytest 退出时有系统临时目录清理权限噪声，返回码为 0。

## 8. 提交清单

待审计通过后执行：

```powershell
git add src/logger.py tests/unit/test_logger.py docs/code-map.md tasks/1.4-logger/status.md tasks/1.4-logger/self-check.md PROGRESS.md
git commit -m "feat: add dual logging system"
```

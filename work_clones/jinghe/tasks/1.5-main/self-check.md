# 自检报告：1.5 入口骨架（最小可启动）

> 执行者：executor-window
> 完成时间：2026-05-18 19:38:06
> 任务卡版本：1.5-v1

## 1. 实现产物

| 文件 | 行数 | 说明 |
|------|------|------|
| src/main.py | 109 | 入口生命周期、退出钩子、信号处理和崩溃日志 |
| src/__main__.py | 10 | `python -m src` 包入口 |
| tests/unit/test_main.py | 121 | 入口骨架单元测试 |
| docs/code-map.md | 36 | 同步记录新增入口模块职责 |
| tasks/1.5-main/status.md | 7 | 执行状态记录 |

## 2. 验收清单逐条勾选

- [x] `src/main.py` 存在，包含 `parse_args`, `init_app`, `shutdown`, `main` 四个函数 + `APP_VERSION` 常量
- [x] `src/__main__.py` 存在，使 `python -m src` 能启动
- [x] 所有公共函数有类型注解 + docstring
- [x] `python -m src` 能启动，打印启动日志后正常退出（退出码 0）
- [x] `python -m src --silent` 不输出到控制台，但 app.log 有启动记录
- [x] 启动后 `%APPDATA%\镜合\config\app.toml` 存在
- [x] 启动后 `%APPDATA%\镜合\logs\app.log` 有启动日志
- [x] app.log 中包含 `镜合 启动 v0.1.0` 和启动时间
- [x] 手动在 main 中 raise RuntimeError 后，crash.log 包含完整 traceback
- [x] crash.log 中时间戳格式正确（YYYY-MM-DD HH:MM:SS）
- [x] Ctrl+C 触发优雅退出，app.log 有退出记录
- [x] 文件 ≤ 300 行，函数 ≤ 50 行
- [x] 无裸 print（所有输出走 logger）
- [x] `tests/unit/test_main.py` 存在且 `pytest tests/unit/test_main.py -v` 全绿

## 3. 测试结果

指定验证命令：

```text
cmd: pytest tests/unit/test_main.py -v
exit code: 0
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0 -- C:\Users\Administrator\Miniconda3\python.exe
cachedir: .pytest_cache
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
plugins: anyio-4.12.1
collecting ... collected 10 items

tests/unit/test_main.py::test_parse_args_default PASSED                  [ 10%]
tests/unit/test_main.py::test_parse_args_silent PASSED                   [ 20%]
tests/unit/test_main.py::test_init_app_creates_resources PASSED          [ 30%]
tests/unit/test_main.py::test_main_normal_exit PASSED                    [ 40%]
tests/unit/test_main.py::test_main_silent PASSED                         [ 50%]
tests/unit/test_main.py::test_main_registers_shutdown_and_signal PASSED  [ 60%]
tests/unit/test_main.py::test_startup_log_contains_version_and_time PASSED [ 70%]
tests/unit/test_main.py::test_shutdown_saves_and_logs_exit PASSED        [ 80%]
tests/unit/test_main.py::test_crash_log_written PASSED                   [ 90%]
tests/unit/test_main.py::test_sigint_handler_exits_zero PASSED           [100%]

============================= 10 passed in 0.48s ==============================
```

阶段一单元测试：

```text
cmd: pytest tests/unit/ -v
exit code: 0
collected 51 items
tests/unit/test_config.py ..........
tests/unit/test_logger.py ..........
tests/unit/test_main.py ..........
tests/unit/test_paths.py ...........
tests/unit/test_timestamp.py ..........
============================= 51 passed in 2.48s ==============================
```

手动验证：

```text
cmd: python -m src
exit code: 0
console: 启动/退出日志已输出（当前 cmd 编码下中文显示为乱码）

cmd: python -m src --silent
exit code: 0
console: no output
```

真实 `%APPDATA%` 检查：

```text
%APPDATA%\镜合\config\app.toml exists: True
%APPDATA%\镜合\logs\app.log exists: True
app.log contains startup and shutdown records.
```

说明：非提权沙箱运行 `python -m src` 时无法写入真实 `%APPDATA%`，已按权限规则在沙箱外完成手动验证。当前机器 pytest 全量退出时仍会输出系统临时目录清理权限噪声，返回码为 0。

## 4. 关键决策实现说明

- `parse_args()` 仅支持 `--silent`，默认非静默。
- `init_app()` 按路径 → 日志 → 配置顺序执行：先确保数据目录存在，再用 `setup_logging()` 初始化日志，随后加载 `Config(get_config_path())`。
- 非 silent 使用 DEBUG 级别，因此 logger 控制台 handler 输出启动/退出日志；silent 使用 INFO 级别，不添加控制台 handler。
- `main()` 注册 `atexit.register(shutdown, config)` 和 `signal.SIGINT` 处理器，当前阶段没有事件循环，初始化完成后返回 0。
- 顶层异常由 `main()` 捕获，使用 `_write_crash_log()` 直接追加写入 crash.log，不依赖 logging 系统；如果日志目录本身创建失败，则 fallback 到当前工作目录 `logs/crash.log`。
- `src/__main__.py` 调用 `sys.exit(main())`，支持 `python -m src`。

## 5. 偏离任务卡的地方

无。

## 6. 自查清单

- [x] 文件均小于 300 行
- [x] 函数均小于 50 行
- [x] 公共函数均有类型注解和 docstring
- [x] 无裸 `print`
- [x] crash.log 直接 open 追加写，不走 logging
- [x] signal 处理器调用 `sys.exit(0)`，可触发 atexit
- [x] `--silent` 模式不输出控制台
- [x] 本步骤未新增业务数据原子写文件
- [x] 时间戳统一使用 `now_str()`
- [x] 文档时间戳精确到秒
- [x] 已更新 `docs/code-map.md`

## 7. 已知问题与遗留

- 当前 cmd 控制台编码会把中文日志显示为乱码；日志文件本身使用 utf-8 写入。
- 当前机器 pytest 全量退出时有系统临时目录清理权限噪声，返回码为 0。

## 8. 提交清单

待审计通过后执行：

```powershell
git add src/main.py src/__main__.py tests/unit/test_main.py docs/code-map.md tasks/1.5-main/status.md tasks/1.5-main/self-check.md PROGRESS.md
git commit -m "feat: add minimal app entrypoint"
```

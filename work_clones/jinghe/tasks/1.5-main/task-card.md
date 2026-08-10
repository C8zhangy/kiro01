# 任务卡：1.5 入口骨架（最小可启动）

> 规划者：planner-window
> 创建时间：2026-05-18 19:32:10
> 任务卡版本：1.5-v1
> 对应开发步骤：docs/dev-steps/01-stage1-infrastructure.md 步骤 1.5

---

## 1. 任务范围

**做什么**：
- 创建 `src/main.py`，实现程序入口生命周期：解析参数 → 初始化日志 → 加载配置 → 注册退出钩子 → 打印启动消息 → 退出
- 创建 `src/__main__.py`，让 `python -m src` 能启动
- 创建 `tests/unit/test_main.py`，覆盖核心验证用例

**不做什么**：
- 不写任何同步业务逻辑（阶段二的事）
- 不启动 GUI（阶段三的事）
- 不启动事件循环/watchdog（阶段二的事）
- 不做 PyInstaller 打包相关处理

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 实际接口 |
|---------|-----------|---------|
| 1.2 | `src/utils/paths.py` | `get_config_path()`, `get_log_dir()`, `get_app_data_dir()` |
| 1.2.5 | `src/utils/timestamp.py` | `now_str()` |
| 1.3 | `src/config.py` | `Config(path)`, `config.load()`, `config.save()`, `config.get(key)` |
| 1.4 | `src/logger.py` | `setup_logging(level, log_dir)`, `get_app_logger(name)` |

---

## 3. 接口契约

**文件**：`src/main.py`

```python
import sys
import signal
import atexit
import logging
from argparse import Namespace
from pathlib import Path

from src.config import Config
from src.logger import setup_logging, get_app_logger
from src.utils.paths import get_config_path, get_log_dir, get_app_data_dir
from src.utils.timestamp import now_str


APP_VERSION: str = "0.1.0"


def parse_args(argv: list[str] | None = None) -> Namespace:
    """解析命令行参数。

    支持的参数：
    - --silent: 静默模式（不输出到控制台，开机自启用）

    Args:
        argv: 参数列表，None 时使用 sys.argv[1:]

    Returns:
        解析后的 Namespace 对象
    """


def init_app(args: Namespace) -> Config:
    """初始化应用。

    按固定顺序执行：
    1. 确保数据目录存在 (get_app_data_dir)
    2. 初始化日志 (setup_logging)
       - silent 模式下用 INFO 级别且不输出控制台
       - 非 silent 下用 DEBUG 级别
    3. 加载配置 (Config.load)
    4. 记录启动日志

    Args:
        args: 解析后的命令行参数

    Returns:
        加载好的 Config 实例
    """


def shutdown(config: Config) -> None:
    """优雅退出。

    执行：
    1. 保存配置
    2. 记录退出日志（含退出时间）

    Args:
        config: 当前配置实例
    """


def main(argv: list[str] | None = None) -> int:
    """程序主入口。

    完整生命周期：
    1. parse_args
    2. init_app
    3. 注册 atexit.register(shutdown, config)
    4. 注册 signal.SIGINT 处理（触发 sys.exit(0)）
    5. 当前阶段：打印启动成功后直接退出（后续阶段加事件循环）

    顶层异常处理：
    - 捕获所有未处理异常
    - 写入 crash.log（位于 log_dir）
    - 记录完整 traceback
    - 返回退出码 1

    Args:
        argv: 命令行参数列表

    Returns:
        退出码（0=正常，1=异常）
    """
```

**文件**：`src/__main__.py`

```python
"""允许 python -m src 启动程序。"""
from src.main import main
import sys

sys.exit(main())
```

**crash.log 格式**：
```
2025-05-14 14:30:00 | CRASH | 未处理异常
Traceback (most recent call last):
  ...
RuntimeError: xxx
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 启动顺序固定 | 路径 → 日志 → 配置 | 日志初始化需要路径；配置加载的错误需要日志记录 |
| --silent 控制控制台输出 | silent=INFO 无控制台；非 silent=DEBUG 有控制台 | 开机自启不需要控制台；开发时需要 DEBUG |
| crash.log 独立于 app.log | 单独文件，不走 RotatingFileHandler | 崩溃时 logging 系统本身可能已损坏 |
| crash.log 写入方式 | 直接 `open(..., 'a')` 追加写 | 不依赖 logging 系统，最简单最可靠 |
| 信号处理 | `signal.signal(SIGINT, handler)` 里 `sys.exit(0)` | 触发 atexit，走优雅退出路径 |
| 当前阶段直接退出 | main 返回 0 | 没有事件循环时不阻塞，后续步骤加循环 |

---

## 5. 验收标准

- [ ] `src/main.py` 存在，包含 `parse_args`, `init_app`, `shutdown`, `main` 四个函数 + `APP_VERSION` 常量
- [ ] `src/__main__.py` 存在，使 `python -m src` 能启动
- [ ] 所有公共函数有类型注解 + docstring
- [ ] `python -m src` 能启动，打印启动日志后正常退出（退出码 0）
- [ ] `python -m src --silent` 不输出到控制台，但 app.log 有启动记录
- [ ] 启动后 `%APPDATA%\镜合\config\app.toml` 存在
- [ ] 启动后 `%APPDATA%\镜合\logs\app.log` 有启动日志
- [ ] app.log 中包含 `镜合 启动 v0.1.0` 和启动时间
- [ ] 手动在 main 中 raise RuntimeError 后，crash.log 包含完整 traceback
- [ ] crash.log 中时间戳格式正确（YYYY-MM-DD HH:MM:SS）
- [ ] Ctrl+C 触发优雅退出，app.log 有退出记录
- [ ] 文件 ≤ 300 行，函数 ≤ 50 行
- [ ] 无裸 print（所有输出走 logger）
- [ ] `tests/unit/test_main.py` 存在且 `pytest tests/unit/test_main.py -v` 全绿

---

## 6. 验证用例

**用例 1：正常启动退出**
```python
def test_main_normal_exit():
    """main() 正常启动并返回 0"""
    from src.main import main
    assert main([]) == 0
```

**用例 2：silent 模式**
```python
def test_main_silent(capsys):
    """--silent 模式不输出到控制台"""
    from src.main import main
    main(["--silent"])
    captured = capsys.readouterr()
    assert captured.out == ""
```

**用例 3：parse_args 默认值**
```python
def test_parse_args_default():
    from src.main import parse_args
    args = parse_args([])
    assert args.silent is False
```

**用例 4：parse_args silent**
```python
def test_parse_args_silent():
    from src.main import parse_args
    args = parse_args(["--silent"])
    assert args.silent is True
```

**用例 5：init_app 创建目录和文件**
```python
def test_init_app_creates_resources(tmp_path, monkeypatch):
    """init_app 后配置文件和日志目录存在"""
    # monkeypatch get_app_data_dir / get_log_dir / get_config_path 指向 tmp_path
    ...
```

**用例 6：异常写入 crash.log**
```python
def test_crash_log_written(tmp_path, monkeypatch):
    """未处理异常写入 crash.log"""
    # monkeypatch log_dir 指向 tmp_path
    # 注入一个会 raise 的初始化步骤
    ...
```

运行命令：`pytest tests/unit/test_main.py -v`

**手动验证（补充）**：
```cmd
python -m src
python -m src --silent
```

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| crash.log 写入时 logging 可能已损坏 | 直接用 open 追加写，不走 logging |
| signal.SIGINT 在 PyInstaller 无窗口模式不生效 | 当前阶段是控制台应用，能正常处理；后续 GUI 阶段另处理 |
| atexit 不保证在 SIGKILL 时执行 | 可接受，SIGKILL 是强杀 |
| 测试中调用 main 会真实创建 %APPDATA% 下的文件 | 用 monkeypatch 替换路径函数 |
| `python -m src` 需要 src 是 package | __init__.py 已在步骤 1.1 创建 |

---

## 8. 自检指南

1. 确认 4 个函数签名与第 3 节一致
2. 确认启动顺序：路径 → 日志 → 配置
3. 确认 crash.log 使用直接 open 写入，不走 logging
4. 确认 signal 处理器里调用 sys.exit(0)（触发 atexit）
5. 确认 --silent 模式下 setup_logging 的 level 和控制台行为
6. 跑 `pytest tests/unit/test_main.py -v` 全绿
7. 手动执行 `python -m src` 和 `python -m src --silent` 验证
8. 文件行数检查
9. 更新 `docs/code-map.md`（新增 main.py 模块）
10. 阶段一最终确认：`pytest tests/unit/ -v` 全绿

---

## 9. 退回条件

以下情况执行者应退回：
- 对 crash.log 的写入策略有分歧（当前已明确：直接 open 追加，不走 logging）
- 对 --silent 的具体行为有疑问（当前已明确：INFO 级别无控制台 handler）
- 对测试中如何 mock 路径函数有困难（当前约定：用 monkeypatch 替换 get_app_data_dir 等）
- 对 `python -m src` 的包结构有疑问（当前：需要 src/__main__.py）

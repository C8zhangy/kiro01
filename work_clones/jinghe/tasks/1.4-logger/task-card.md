# 任务卡：1.4 双日志系统

> 规划者：planner-window
> 创建时间：2026-05-18 19:23:35
> 任务卡版本：1.4-v1
> 对应开发步骤：docs/dev-steps/01-stage1-infrastructure.md 步骤 1.4

---

## 1. 任务范围

**做什么**：
- 创建 `src/logger.py`，实现运行日志 + 业务日志双通道，支持轮转
- 创建 `tests/unit/test_logger.py`，覆盖所有验证用例

**不做什么**：
- 不修改其他模块（main.py 是步骤 1.5 的事）
- 不引入第三方日志库（用标准 logging）
- 不做日志分析工具

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 实际接口 |
|---------|-----------|---------|
| 1.2 | `src/utils/paths.py` 的 `get_log_dir()` | `get_log_dir() -> Path`，返回 `%APPDATA%\镜合\logs\`（已确保存在） |

---

## 3. 接口契约

**文件**：`src/logger.py`

```python
import logging
from pathlib import Path


def setup_logging(level: str = "INFO", log_dir: Path | None = None) -> None:
    """初始化全局日志配置。

    创建两个独立日志通道：
    - 运行日志 (app.log)：记录程序运行状态，所有模块共用
    - 业务日志 (sync.log)：记录同步操作，独立不混入运行日志

    幂等性：重复调用不会重复添加 handler。

    Args:
        level: 日志级别字符串（"DEBUG"/"INFO"/"WARNING"/"ERROR"）
        log_dir: 日志目录路径。None 时使用 get_log_dir() 默认路径。

    行为：
    - 运行日志：RotatingFileHandler → app.log（10MB × 5 份）
    - 业务日志：RotatingFileHandler → sync.log（10MB × 5 份）
    - DEBUG 级别下额外添加 StreamHandler（控制台输出）
    """


def get_app_logger(module_name: str) -> logging.Logger:
    """获取运行日志的 logger。

    返回以 module_name 为名的 logger，它的输出通过根 logger 流入 app.log。

    Args:
        module_name: 模块名，通常传 __name__

    Returns:
        配置好的 Logger 实例
    """


def get_sync_logger() -> logging.Logger:
    """获取业务日志的 logger。

    返回名为 'sync' 的独立 logger，propagate=False，
    输出只进 sync.log，不会回流到 app.log。

    Returns:
        业务日志 Logger 实例
    """
```

**日志格式**：
```
2025-05-14 14:30:00 | module_name | INFO | 消息内容
```

对应 format string：
```python
LOG_FORMAT = "%(asctime)s | %(name)s | %(levelname)s | %(message)s"
LOG_DATEFMT = "%Y-%m-%d %H:%M:%S"
```

**轮转参数**：
```python
MAX_BYTES = 10 * 1024 * 1024  # 10MB
BACKUP_COUNT = 5
```

**异常约定**：
- `setup_logging()` 不抛异常；如果日志目录创建失败，让 OSError 自然上抛
- `get_app_logger()` / `get_sync_logger()` 永远返回 Logger，不抛异常

**常量导出**：
```python
LOG_FORMAT: str = "%(asctime)s | %(name)s | %(levelname)s | %(message)s"
LOG_DATEFMT: str = "%Y-%m-%d %H:%M:%S"
MAX_BYTES: int = 10485760  # 10MB
BACKUP_COUNT: int = 5
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 双 logger 隔离 | sync logger 的 `propagate=False` | 业务日志不混入运行日志，审计清晰 |
| 用标准 logging | 不引入 loguru 等三方库 | 零依赖、与 Python 生态兼容、轻量 |
| 幂等 setup | 检查根 logger 是否已有 handler | 防止多次调用重复添加 |
| 编码 utf-8 | FileHandler 显式指定 | Windows 默认可能是 GBK，中文路径会乱码 |
| DEBUG 下开控制台 | StreamHandler | 开发调试方便，生产环境用 INFO 关闭 |
| RotatingFileHandler + delay=True | 延迟打开文件 | 避免启动时文件竞争 |

---

## 5. 验收标准

- [ ] `src/logger.py` 存在，包含 3 个公共函数 + 4 个常量
- [ ] 所有公共函数有类型注解 + docstring
- [ ] `setup_logging("INFO")` 后 `app.log` 文件被创建在正确目录
- [ ] `get_app_logger("test").info("hello")` 写入 `app.log`，格式为 `时间 | test | INFO | hello`
- [ ] `get_sync_logger().info("synced")` 写入 `sync.log`，**不**出现在 `app.log`
- [ ] 中文消息写入无乱码（utf-8）
- [ ] `setup_logging` 重复调用不重复添加 handler
- [ ] DEBUG 级别下控制台有输出
- [ ] FileHandler 使用 `encoding="utf-8"`
- [ ] FileHandler 使用 `delay=True`
- [ ] 文件 ≤ 300 行，函数 ≤ 50 行
- [ ] 无裸 print
- [ ] `tests/unit/test_logger.py` 存在且 `pytest tests/unit/test_logger.py -v` 全绿

---

## 6. 验证用例

**用例 1：运行日志写入**
```python
def test_app_log_written(tmp_path):
    setup_logging("INFO", tmp_path)
    get_app_logger("test").info("hello")
    content = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "hello" in content
    assert "test" in content
    assert "INFO" in content
```

**用例 2：业务日志隔离**
```python
def test_sync_log_isolation(tmp_path):
    setup_logging("INFO", tmp_path)
    get_sync_logger().info("synced")
    sync_content = (tmp_path / "sync.log").read_text(encoding="utf-8")
    app_content = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "synced" in sync_content
    assert "synced" not in app_content
```

**用例 3：中文支持**
```python
def test_chinese_support(tmp_path):
    setup_logging("INFO", tmp_path)
    get_app_logger("test").info("复制完成：D:\\工作")
    content = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "工作" in content
```

**用例 4：幂等性**
```python
def test_setup_idempotent(tmp_path):
    setup_logging("INFO", tmp_path)
    setup_logging("INFO", tmp_path)
    get_app_logger("test").info("once")
    content = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert content.count("once") == 1  # 不重复写入
```

**用例 5：日志格式正确**
```python
import re

def test_log_format(tmp_path):
    setup_logging("INFO", tmp_path)
    get_app_logger("mymodule").warning("something")
    content = (tmp_path / "app.log").read_text(encoding="utf-8")
    # 格式：YYYY-MM-DD HH:MM:SS | name | LEVEL | message
    assert re.search(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| mymodule \| WARNING \| something", content)
```

**用例 6：DEBUG 级别控制台输出**
```python
def test_debug_console(tmp_path, capsys):
    setup_logging("DEBUG", tmp_path)
    get_app_logger("test").debug("debug msg")
    captured = capsys.readouterr()
    assert "debug msg" in captured.err or "debug msg" in captured.out
```

运行命令：`pytest tests/unit/test_logger.py -v`

**注意**：每个测试用例开始前需要清理 logging 的 handler 状态（`logging.root.handlers.clear()`），避免测试间互相干扰。建议用 fixture：

```python
@pytest.fixture(autouse=True)
def clean_logging():
    yield
    logging.root.handlers.clear()
    sync_logger = logging.getLogger("sync")
    sync_logger.handlers.clear()
```

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| Windows FileHandler 默认 GBK 编码 | 显式 `encoding="utf-8"` |
| RotatingFileHandler 多线程竞争 | 本项目单进程，logging 内置 lock 够用 |
| sync logger propagate 忘设 False | 验收标准和测试用例覆盖此点 |
| 模块导入时触发 setup_logging | 不在模块顶层调用，留给 main.py |
| 测试间 handler 状态污染 | fixture 清理 |

---

## 8. 自检指南

1. 确认 3 个函数签名与第 3 节一致
2. 确认 sync logger 的 `propagate = False`
3. 确认 FileHandler 使用 `encoding="utf-8"` 和 `delay=True`
4. 确认幂等性检查逻辑（不重复添加 handler）
5. 确认格式字符串和日期格式与第 3 节常量一致
6. 跑 `pytest tests/unit/test_logger.py -v` 全绿
7. 文件行数检查
8. 更新 `docs/code-map.md`（新增 logger.py 模块）

---

## 9. 退回条件

以下情况执行者应退回：
- 轮转测试需要写入 11MB 数据耗时过长（当前约定：不在单元测试中测轮转，轮转由 RotatingFileHandler 标准库保证）
- 对 DEBUG 控制台输出的具体格式有疑问（当前约定：与文件格式一致）
- 对测试中如何清理 logging 状态有分歧（当前约定：用 fixture 清理 root 和 sync logger 的 handlers）

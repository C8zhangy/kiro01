# 任务卡：1.2-logging 日志系统
> 规划者：kiro-opus-4.6 | 时间：2026-05-23 22:56:25 | 版本：1.2-logging-v1
> 对应：docs/dev-steps 步骤 1.2

---

## 1. 任务范围

**做什么**：
- 新建 `src/bootstrap/logging_center.py`，实现异步队列日志系统
- QueueHandler + 独立守护线程消费日志队列
- 物理日志写入 `{data_dir}/00 运行日志/System_Log_YYYYMMDD.txt`，按天轮转
- 队列满时丢弃最旧消息并累计计数
- 提供模块级 `get_logger(module_name)` 工厂函数
- ERROR 级别自动附加 task_id/file/row_index/函数名/堆栈

**不做什么**：
- 不实现 GUI 日志面板
- 不修改 config_loader 本身
- 不实现日志远程上报

---

## 2. 依赖检查

| 依赖步骤 | 需要的接口 | 签名 |
|----------|-----------|------|
| 1.1 config_loader | 获取日志路径基目录 | `LoadedConfig.app.data_dir -> Path` |
| 1.1 config_loader | 获取日志级别 | `LoadedConfig.app.log_level -> str` |

---

## 3. 接口契约

```python
# src/bootstrap/logging_center.py
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any


def init_logging(data_dir: Path, log_level: str = "INFO") -> None:
    """初始化日志系统：创建队列、启动消费线程、配置 root logger。

    应在应用启动时调用一次。
    """
    ...


def shutdown_logging() -> None:
    """停止日志消费线程，刷新并关闭所有 handler。"""
    ...


def get_logger(module_name: str) -> logging.Logger:
    """返回带模块名的 Logger 实例。"""
    ...


class _DropOldestQueueHandler(logging.handlers.QueueHandler):
    """队列满时丢弃最旧消息并计数。"""

    dropped_count: int

    def enqueue(self, record: logging.LogRecord) -> None:
        """非阻塞入队；队列满则移除队首并计数。"""
        ...


class _ErrorContextFilter(logging.Filter):
    """为 ERROR+ 级别记录注入 task_id / file / row_index / func_name / traceback。"""

    def filter(self, record: logging.LogRecord) -> bool:
        ...


# 日志格式常量
LOG_FORMAT: str = "%(asctime)s | %(module_name)s | %(levelname)s | %(message)s"
LOG_DATE_FORMAT: str = "%Y-%m-%d %H:%M:%S"
LOG_SUBDIR: str = "00 运行日志"
LOG_FILENAME_PATTERN: str = "System_Log_%Y%m%d.txt"
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 异步方式 | `queue.Queue` + 守护线程 | stdlib 足够，无需第三方；守护线程随主进程退出 | 必须提供 `shutdown_logging` 保证最后刷盘 |
| 队列容量 | 固定 10000 条 | 平衡内存与吞吐 | 过小会频繁丢弃，需在计数中暴露 |
| 队列满策略 | 丢弃最旧 + `dropped_count` 累加 | 保证写入线程不阻塞 | 丢弃计数需线程安全（`queue.get_nowait`） |
| 轮转方式 | `TimedRotatingFileHandler(when='midnight')` | 按天切文件，符合需求 | Windows 下 rename 可能被占锁，需 `delay=True` |
| ERROR 上下文 | `logging.Filter` 注入 extra 字段 | 非侵入式，调用方无需改签名 | 堆栈获取用 `traceback.format_stack`，性能可接受 |
| 禁裸 print | 项目约定 + ruff 规则 `T201` | CI 可检测；零运行时开销 | 需在 pyproject.toml 启用规则 |

---

## 5. 验收标准

- [ ] `init_logging(data_dir, log_level)` 调用后，日志目录 `{data_dir}/00 运行日志/` 自动创建
- [ ] 日志文件名为 `System_Log_YYYYMMDD.txt`，按天轮转
- [ ] 日志格式严格为 `YYYY-MM-DD HH:MM:SS | 模块名 | 级别 | 消息`
- [ ] 时间精确到秒（无毫秒尾缀）
- [ ] 多线程（≥4）并发写日志无丢失、写入线程无阻塞
- [ ] 队列满时丢弃最旧，`dropped_count` 正确累加
- [ ] ERROR 级别日志包含 task_id / file / row_index / 函数名 / 堆栈
- [ ] `shutdown_logging()` 后队列清空、文件正常关闭
- [ ] `get_logger("xxx")` 返回的 logger 写入同一物理文件
- [ ] 项目 pyproject.toml 启用 ruff `T201` 规则（禁裸 print）
- [ ] 无第三方依赖（仅 stdlib）

---

## 6. 测试要点

- 单线程写入 100 条日志，文件内容逐行格式校验
- 4+ 线程各写 500 条，验证文件总行数 = 预期、无交错乱行
- 队列容量设为 10，快速灌入 50 条，验证 `dropped_count >= 40`
- 模拟跨午夜写入，确认文件轮转到新日期文件
- ERROR 日志行包含 task_id/file/row_index/函数名/堆栈关键字
- `shutdown_logging()` 后再写日志不抛异常（优雅降级）
- `init_logging` 重复调用幂等，不产生重复 handler

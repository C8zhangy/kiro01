# 任务卡：6.2-security 零出网扫描与安全加固
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 07:20:43 | 版本：6.2-security-v1
> 对应：docs/dev-steps 步骤 6.2

## 1. 任务范围

**做什么**：
- 实现 AST 扫描脚本，检测所有 .py 文件中的网络库导入/调用（socket/requests/urllib/httplib/ftplib）
- 实现硬编码业务词扫描，检测源码中硬编码的分类关键词/标签
- 全流程错误处理巡检：Excel读取异常、SQLite损坏、磁盘空间不足、文件占用
- 确认所有时间戳精确到秒（FR-LOG-09）
- 确认收支并存异常处理（§4.1.7）
- 确认无裸 print（FR-LOG-06）

**不做什么**：
- 不修改业务逻辑代码
- 不新增运行时功能模块

## 2. 依赖检查

| 依赖步骤 | 需要的接口/产物 | 状态 |
|----------|----------------|------|
| 6.1 | 全部源码模块已就绪，可供扫描 | 前置 |

扫描脚本为独立工具，不依赖运行时模块，仅需读取 src/ 目录下 .py 文件。

## 3. 接口契约

```python
# scripts/scan_network_imports.py

import ast
from pathlib import Path

def scan_file_for_network(filepath: Path) -> list[str]:
    """AST扫描单文件，返回违规行描述列表。"""
    ...

def scan_all(src_dir: Path) -> dict[str, list[str]]:
    """扫描目录下所有.py，返回 {文件路径: [违规描述]}。空dict=通过。"""
    ...

BANNED_MODULES: set[str]
# {"socket", "requests", "urllib", "http.client", "ftplib"}
```

```python
# scripts/scan_hardcoded_terms.py

from pathlib import Path

def scan_hardcoded_terms(src_dir: Path, terms_file: Path | None = None) -> dict[str, list[str]]:
    """扫描源码中硬编码业务词。
    
    terms_file: 可选外部词表，默认使用内置检测规则。
    返回 {文件路径: [违规行描述]}。空dict=通过。
    """
    ...
```

```python
# scripts/scan_bare_print.py

import ast
from pathlib import Path

def scan_bare_print(src_dir: Path) -> dict[str, list[str]]:
    """检测裸print调用（非logging）。返回 {文件路径: [违规描述]}。"""
    ...
```

```python
# scripts/security_check.py  (入口聚合)

def run_all_checks(src_dir: Path) -> int:
    """执行全部安全扫描，打印报告，返回exit code（0=通过，1=失败）。"""
    ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 网络检测方式 | AST Import/Attribute 分析 | 比正则更精确，不误报注释/字符串 | 需处理 `from x import y` 和 `__import__` |
| 硬编码词检测 | 正则+白名单排除 | 业务词出现在字符串字面量中才算违规 | 需排除测试文件和配置文件中的合法引用 |
| 扫描集成点 | 打包前脚本，CI/手动均可调用 | 发现即阻断，exit code 非零 | 需确保路径兼容 Windows |
| 错误处理巡检 | 人工审查+checklist确认 | 各模块已实现异常处理，此步骤做确认 | 不遗漏边界场景 |

## 5. 验收标准

- [ ] `scan_network_imports` 能检出 `import socket`、`from requests import get` 等全部禁用模式
- [ ] 对正常代码（如含"socket"字符串但非import）不误报
- [ ] `scan_hardcoded_terms` 能检出源码中硬编码的分类标签/关键词
- [ ] config.toml / settings.toml 中的配置项不被误报为硬编码
- [ ] `scan_bare_print` 检出裸 print，logging.xxx 不误报
- [ ] `run_all_checks` 任一扫描失败则 exit code=1
- [ ] Excel读取异常（格式错/文件损坏）有明确中文错误提示，不崩溃
- [ ] SQLite损坏（integrity_check失败）抛 DatabaseCorruptionError，日志记录
- [ ] 磁盘空间不足抛 InsufficientDiskSpaceError，提前检测
- [ ] 文件被占用时有明确提示，不死锁
- [ ] 收支并存场景（同一交易含收入+支出）处理逻辑正确
- [ ] 所有日志时间戳格式含秒（`%Y-%m-%d %H:%M:%S`）
- [ ] src/ 目录下无裸 print 残留

## 6. 测试要点

- 注入 `import requests` 到临时文件 → 扫描报错
- 字符串中含 "socket" → 不误报
- `from urllib.request import urlopen` → 检出
- `__import__("requests")` → 检出
- 源码含硬编码中文分类词 → 检出
- config 文件中同样的词 → 不报
- 裸 `print("debug")` → 检出；`logger.info(...)` → 不报
- 模拟 openpyxl 抛 InvalidFileException → 程序捕获并提示
- 模拟 SQLite integrity_check 返回非 "ok" → 抛指定异常
- 磁盘剩余 < 阈值 → 抛 InsufficientDiskSpaceError
- 文件被另一进程打开 → 检测到并提示用户关闭

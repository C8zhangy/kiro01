# 任务卡：2.2-column-id 列识别与锚定
> 规划者：kiro-opus-4.6 | 时间：2026-05-23 23:35:41 | 版本：2.2-column-id-v1
> 对应：docs/dev-steps 步骤 2.2

## 1. 任务范围

**做什么**：
- 新建 `src/io_layer/column_identifier.py`
- 锚定列精确匹配：`*交易类型`、`*交易信息`、`银行`、`交易对方名称`
- 辅助列模糊定位：姓名/名称/单位/账户名/户名
- 数据指纹识别：账号、流水号、日期、收入、支出、余额
- 多候选冲突处理：置信度排序 + < 0.7 弹窗标记
- 缓存：用户手动选列结果存 `app_meta` 表
- 必需锚定列缺失 → 结构化错误（含缺失列名）

**不做什么**：
- 不修改 `sheet_identifier.py`（仅消费其输出）
- 不实现弹窗 UI（仅返回需弹窗标记）
- 不处理数据行解析

## 2. 依赖检查

| 依赖步骤 | 消费接口 | 说明 |
|----------|----------|------|
| 2.1 sheet_identifier | `SheetIdentifyResult(sheet_name, header_row, data_start_row)` | 提供表头行号 |
| 1.x sqlite_schema | `app_meta` 表 (key TEXT PK, value TEXT) | 缓存手动列映射 |
| 1.x logging_center | `get_logger(name)` | 日志记录 |

`sheet_identifier.py` 已暴露 `SheetIdentifyResult.header_row`，本步骤读取该行做列扫描。

## 3. 接口契约

```python
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
import sqlite3


class ColumnRole(Enum):
    """列角色枚举。"""
    TRANSACTION_TYPE = "transaction_type"      # *交易类型（锚定·必需）
    TRANSACTION_INFO = "transaction_info"      # *交易信息（锚定·必需）
    BANK = "bank"                              # 银行（锚定·必需）
    COUNTERPARTY = "counterparty"             # 交易对方名称（锚定·必需）
    ACCOUNT_NO = "account_no"                 # 账号（指纹）
    SERIAL_NO = "serial_no"                   # 流水号（指纹）
    DATE = "date"                             # 日期（指纹）
    INCOME = "income"                         # 收入（指纹）
    EXPENSE = "expense"                       # 支出（指纹）
    BALANCE = "balance"                       # 余额（指纹）
    NAME_AUX = "name_aux"                     # 辅助：姓名/名称/单位/账户名/户名


@dataclass(frozen=True)
class ColumnMatch:
    """单列匹配结果。"""
    role: ColumnRole
    col_index: int
    header_text: str
    confidence: float          # 0.0~1.0；锚定列命中=1.0


@dataclass(frozen=True)
class ColumnIdentifyResult:
    """列识别汇总结果。"""
    matches: tuple[ColumnMatch, ...]
    needs_confirm: tuple[ColumnMatch, ...]   # 置信度 < 0.7，需弹窗确认
    missing_required: tuple[ColumnRole, ...] # 缺失的必需锚定列


class MissingRequiredColumnsError(Exception):
    """必需锚定列缺失。"""
    def __init__(self, missing: tuple[ColumnRole, ...]) -> None: ...


def identify_columns(
    sheet: Any,
    header_row: int,
    conn: sqlite3.Connection | None = None,
) -> ColumnIdentifyResult:
    """识别并锚定所有列角色。

    - sheet: openpyxl Worksheet
    - header_row: 表头行号（来自 SheetIdentifyResult）
    - conn: 可选，提供时读写 app_meta 缓存
    - 缺必需列时抛 MissingRequiredColumnsError
    """
    ...


def save_column_override(
    conn: sqlite3.Connection,
    file_key: str,
    role: ColumnRole,
    col_index: int,
) -> None:
    """将用户手动选列结果缓存到 app_meta。"""
    ...


def load_column_overrides(
    conn: sqlite3.Connection,
    file_key: str,
) -> dict[ColumnRole, int]:
    """读取缓存的手动列映射。"""
    ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 锚定列匹配方式 | 精确 strip 比较 | HR-18 明确要求不做模糊 | 前后空格/全半角需 strip+normalize |
| 指纹识别粒度 | 采样前 N 行数据做正则 | 表头可能无法区分收入/支出 | 空列或混合格式导致误判 |
| 置信度阈值 | 0.7 分界弹窗 | 需求规定 | 阈值硬编码为常量便于后续调参 |
| 缓存 key 设计 | `col_override:{file_key}:{role}` | 同文件不同角色独立覆盖 | file_key 需稳定（用文件名 hash） |
| 辅助列缺失处理 | WARNING 不报错 | 需求明确 | 下游需判空处理 |

## 5. 验收标准

- [ ] `identify_columns` 对含 4 个锚定列的标准表返回完整 `ColumnIdentifyResult`
- [ ] 锚定列严格匹配：`*交易类型` / `*交易信息` / `银行` / `交易对方名称`，confidence=1.0
- [ ] 缺少任一必需锚定列 → 抛 `MissingRequiredColumnsError`，消息含具体缺失列名
- [ ] 辅助列（姓名/名称/单位/账户名/户名）缺失仅记 WARNING，不报错
- [ ] 数据指纹能区分：account_no / serial_no / date / income / expense / balance
- [ ] 多候选同角色时，取 confidence 最高者；< 0.7 归入 `needs_confirm`
- [ ] `save_column_override` / `load_column_overrides` 正确读写 app_meta
- [ ] 有缓存时优先使用缓存列映射，跳过指纹识别
- [ ] 所有公开函数有类型注解和 docstring

## 6. 测试要点

- 标准 4 锚定列全存在 → 全部匹配 confidence=1.0
- 缺 `*交易信息` → MissingRequiredColumnsError 含该列名
- 辅助列 "户名" 出现 → 匹配为 NAME_AUX
- 两列都像日期 → 取 confidence 高者，低者入 needs_confirm
- 纯数字列区分账号 vs 流水号（位数/前缀差异）
- 收入/支出列含负数或空值 → 仍正确识别
- 有 app_meta 缓存 → 直接返回缓存结果
- 表头含前后空格 → strip 后仍能精确匹配

# 任务卡：2.4-kind-periodic 户类识别与周期分析
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 00:01:57 | 版本：2.4-kind-periodic-v1
> 对应：docs/dev-steps 步骤 2.4

## 1. 任务范围

**做什么**：
- `feature/subject_kind_detector.py`：本方姓名提取（姓名列优先→文件名）+ 户类判定（personal/corporate）
- `feature/periodic_analyzer.py`：SQLite 窗口函数计算周期特征，写入 periodic_cache 表
- `dedup/dedup_key_builder.py`：8 字段 canonical 规范化 → sha256 去重键

**不做什么**：
- 不修改 excel_reader / column_identifier 等已有模块
- 不实现 UI 或报表展示
- 不处理 periodic_cache 的下游消费逻辑

## 2. 依赖检查

| 依赖步骤 | 提供接口 | 本步骤使用方式 |
|----------|----------|---------------|
| 2.2 (列识别) | `identify_columns() → ColumnIdentifyResult` | 获取姓名列、金额列、日期列等角色定位 |
| 2.3 (特征提取) | `counterparty_hash.compute_counterparty_hash(...)` | 周期分析按 counterparty_hash 分组 |
| 1.3 (SQLite schema) | `sqlite_schema` 建表（含 periodic_cache 表） | 周期结果写入 periodic_cache |

## 3. 接口契约

```python
# === feature/subject_kind_detector.py ===

from enum import Enum
from typing import Optional

class SubjectKind(Enum):
    PERSONAL = "personal"
    CORPORATE = "corporate"
    UNKNOWN = "unknown"

def extract_subject_name(
    name_cell: Optional[str],
    filename: Optional[str],
) -> Optional[str]:
    """从姓名列或文件名提取本方姓名。优先级：name_cell > filename前缀。"""
    ...

def detect_subject_kind(name: Optional[str]) -> SubjectKind:
    """判定户类。2-4字中文→personal；含公司/有限/集团等→corporate；否则unknown。"""
    ...


# === feature/periodic_analyzer.py ===

import sqlite3
from dataclasses import dataclass

@dataclass(frozen=True)
class PeriodicResult:
    counterparty_hash: str
    same_pair_count_90d: int
    amount_cv_90d: float
    interval_days_median: float
    day_of_month_mode: int
    is_periodic: bool

def analyze_periodic(conn: sqlite3.Connection, file_id: str) -> list[PeriodicResult]:
    """对指定 file_id 的流水执行周期分析，结果写入 periodic_cache 并返回。"""
    ...


# === dedup/dedup_key_builder.py ===

def canonicalize_field(value: str | None, role: str) -> str:
    """按角色规范化单字段。空值→'<EMPTY>'；金额去逗号；日期统一格式等。"""
    ...

def build_dedup_key(fields: dict[str, str | None]) -> str:
    """8字段 canonical → JSON数组 → sha256 hex digest。"""
    ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 户类关键词匹配方式 | 正则 `re.search` | 关键词列表短、无需自动机 | 注意"银行"不应匹配为corporate（是机构非客户） |
| 文件名姓名提取 | 分隔符切割取首段 | 文件名格式 `姓名_银行.xlsx` | 文件名可能含路径分隔符，需用 basename |
| 周期判定阈值 | same_pair≥3 且 interval_median∈[25,35] | 月度周期典型区间 | CV 过高时即使间隔规律也应排除 |
| canonical 金额 | 去逗号、strip、转 Decimal 再 str | "1,234.56"=="1234.56" | 负号/括号表示负数需统一 |
| 空值表示 | `<EMPTY>` 字符串 | 避免 null/None 在 JSON 中歧义 | 确保所有 8 字段缺失时都走此路径 |

## 5. 验收标准

- [ ] `detect_subject_kind("张三")` → `SubjectKind.PERSONAL`
- [ ] `detect_subject_kind("XX有限公司")` → `SubjectKind.CORPORATE`
- [ ] `detect_subject_kind("深圳市XX集团")` → `SubjectKind.CORPORATE`
- [ ] `extract_subject_name(None, "张三_工商银行.xlsx")` → `"张三"`
- [ ] `extract_subject_name("李四", "张三_工商银行.xlsx")` → `"李四"`（姓名列优先）
- [ ] 28-33 天间隔、同对手方≥3 次 → `is_periodic=True`
- [ ] 不规律间隔（如 5,60,12 天）→ `is_periodic=False`
- [ ] `canonicalize_field("1,234.56", "amount")` == `canonicalize_field("1234.56", "amount")`
- [ ] 相同交易不同格式生成相同 dedup_key hash
- [ ] 8 字段全为 None 时，dedup_key 仍可正常生成（全 `<EMPTY>`）
- [ ] periodic_cache 表写入记录数 == 分析的 counterparty_hash 去重数

## 6. 测试要点

- 个人户边界：1字/5字中文名 → UNKNOWN
- 对公户：所有 13 个关键词逐一覆盖
- 文件名无下划线/无中文 → 返回 None
- 周期分析：空流水文件 → 返回空列表不报错
- 周期分析：仅 1 条记录的对手方 → same_pair=1, is_periodic=False
- amount_cv 极高（>1.0）但间隔规律 → is_periodic=False
- canonical：日期 "2024/1/5" 与 "2024-01-05" 统一
- canonical：金额含括号 "(500)" 视为负数 "-500"
- dedup_key：字段顺序变化不影响 hash（因为按固定 key 排序）

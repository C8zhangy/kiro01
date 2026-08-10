# 任务卡：2.3-feature 特征工程
> 规划者：kiro-opus-4.6 | 时间：2026-05-23 23:51:53 | 版本：2.3-feature-v1
> 对应：docs/dev-steps 步骤 2.3

---

## 1. 任务范围

**做什么**：
- 实现 6 个特征模块：cell_type_probe、freetext_builder、entity_extractor、counterparty_hash、amount_bucket、feature_row
- 10 种单元格类型推断；freetext 池化；pyahocorasick 实体扫描；对方哈希；金额桶化+对数变换；单行特征汇总

**不做什么**：
- 不涉及 UI / 报告输出
- 不涉及模型训练或分类逻辑
- 不修改 io_layer / bootstrap 层已有代码

---

## 2. 依赖检查

| 依赖步骤 | 需要的接口 | 说明 |
|-----------|-----------|------|
| 2.2 (列识别) | `ColumnIdentifyResult`（含 role→列索引映射） | 确定哪些列参与特征提取 |
| 1.3 (SQLite schema) | `samples` 表 `SELECT label, keywords FROM samples` | 动态构建实体词典 |

---

## 3. 接口契约

```python
# ─── feature/cell_type_probe.py ───
from enum import Enum
from typing import Any

class CellType(Enum):
    AMOUNT = "amount"
    DATE = "date"
    CARD_NO = "card_no"
    ACCOUNT_NO = "account_no"
    SERIAL_NO = "serial_no"
    NAME_PERSON = "name_person"
    NAME_ORG = "name_org"
    FREETEXT = "freetext"
    SEQUENCE = "sequence"
    EMPTY = "empty"

def probe_cell_type(value: Any) -> CellType:
    """推断单个单元格值的类型。None/空白→EMPTY。"""
    ...

# ─── feature/freetext_builder.py ───
from typing import Sequence, Any

def build_freetext_concat(row_values: Sequence[Any], cell_types: Sequence[CellType]) -> str:
    """将非 sequence/empty 的 freetext 类型单元格拼接为单字符串，空格分隔。"""
    ...

# ─── feature/entity_extractor.py ───
import sqlite3
from typing import List

class EntityExtractor:
    """基于 pyahocorasick 的实体抽取器。"""

    def __init__(self, conn: sqlite3.Connection) -> None:
        """从 samples 表构建 Aho-Corasick 自动机；无样本时自动机为空。"""
        ...

    def rebuild(self, conn: sqlite3.Connection) -> None:
        """重新加载词典（样本更新后调用）。"""
        ...

    def extract(self, text: str) -> List[str]:
        """返回 text 中命中的实体标签列表；词典为空时返回 []。"""
        ...

# ─── feature/counterparty_hash.py ───
def compute_counterparty_hash(
    account_no: str | None,
    card_no: str | None,
    name: str | None,
) -> str:
    """将对方账号/卡号/名称拼接后取 SHA-256 前16位hex。全None返回空串。"""
    ...

# ─── feature/amount_bucket.py ───
from typing import Tuple

def bucket_amount(net_amount: float) -> Tuple[int, float]:
    """
    返回 (bucket_id, net_amount_log)。
    bucket_id: 0-4 共5档。
    net_amount_log: sign(net_amount) * log1p(abs(net_amount))。
    """
    ...

# ─── feature/feature_row.py ───
from dataclasses import dataclass
from typing import List

@dataclass(frozen=True, slots=True)
class FeatureRow:
    """单行交易特征汇总。"""
    freetext_concat: str
    entity_hits: List[str]
    counterparty_hash: str
    amount_bucket: int
    net_amount_log: float
    cell_types: List[CellType]
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 类型推断策略 | 正则优先级链（上→下短路） | 简单可调，无外部依赖 | 正则顺序错误导致 card_no 误判 account_no |
| 实体词典生命周期 | 实例持有自动机，rebuild 方法热更新 | 样本入库后可增量刷新 | rebuild 期间并发读需确认 ahocorasick 线程安全 |
| 金额桶边界 | [0,100), [100,1k), [1k,10k), [10k,100k), [100k,+∞) | 与银行常见分段对齐 | 边界值归属需统一为左闭右开 |
| 哈希算法 | SHA-256 截断 16 hex | 碰撞率可忽略，长度可控 | 全 None 需特殊处理避免哈希空串 |

---

## 5. 验收标准

- [ ] `probe_cell_type` 对 10 种类型各至少 3 个样例判断正确
- [ ] `EMPTY` 覆盖 None、空字符串、纯空白
- [ ] `build_freetext_concat` 跳过 SEQUENCE 和 EMPTY 类型单元格
- [ ] `build_freetext_concat` 输出无前后多余空格
- [ ] `EntityExtractor.__init__` 在 samples 表为空时不报错，`extract` 返回 `[]`
- [ ] `EntityExtractor.extract` 能命中词典中的多个实体（重叠匹配）
- [ ] `compute_counterparty_hash` 全 None 输入返回空串
- [ ] `compute_counterparty_hash` 相同输入产生确定性结果
- [ ] `bucket_amount` 5 档边界左闭右开，负数取绝对值分桶
- [ ] `net_amount_log` 公式：`sign * log1p(abs(net_amount))`，net_amount=0 时结果为 0.0
- [ ] `FeatureRow` 为 frozen dataclass，字段类型注解完整

---

## 6. 测试要点

- probe: 金额含千分符 "1,234.56" → AMOUNT
- probe: 19位纯数字 → CARD_NO；非19位纯数字含短横 → ACCOUNT_NO
- probe: 日期多种格式（2024-01-01 / 2024/1/1 / 20240101）→ DATE
- probe: 含"公司/集团/有限" → NAME_ORG；2-4字中文无公司后缀 → NAME_PERSON
- freetext: 行含 AMOUNT+FREETEXT+SEQUENCE+EMPTY → 仅拼 FREETEXT 对应值
- entity: 词典含"张三"+"李四"，文本"付给张三和李四" → ["张三","李四"]
- entity: 空词典 + 任意文本 → []
- hash: ("6228xxxx", None, "张三") 与 ("6228xxxx", None, "张三") 结果一致
- bucket: 0→bucket0, 99.99→bucket0, 100→bucket1, 100000→bucket4
- bucket: -500 → bucket_id=1, net_amount_log < 0

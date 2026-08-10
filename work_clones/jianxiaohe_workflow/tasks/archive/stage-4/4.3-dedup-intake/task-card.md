# 任务卡：4.3-dedup-intake 去重引擎与样本入库
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 01:25:22 | 版本：4.3-dedup-intake-v1
> 对应：automation/docs/dev-steps/stage-4-output.md 步骤 4.3

---

## 1. 任务范围

**做什么**：
- `dedup/dedup_engine.py`：去重键命中→revision_log→删老→插新，label_source判定，系统覆盖人工时返回确认列表
- `dedup/revision_log.py`：revision_log写入封装（old_sample_json完整快照）
- `persistence/repo_samples.py`：samples表CRUD
- `persistence/repo_entity_dict.py`：entity_dict表操作
- `persistence/repo_periodic_cache.py`：periodic_cache表操作
- `persistence/repo_task_history.py`：task_history表写入
- `persistence/repo_decision_log.py`：decision_log表写入
- 入库后索引增量更新（FTS5 upsert + entity_extractor rebuild + periodic_cache更新）
- import_batch_id生成（YYYYMMDD_HHMMSS_序号）、标签编号冲突检测

**不做什么**：不做UI层弹窗逻辑、不做撤销功能（P2）、不做边车副本对比判定human/auto的上游逻辑

---

## 2. 依赖检查

| 依赖步骤 | 模块 | 需要的接口签名 |
|---|---|---|
| 2.4 | `dedup/dedup_key_builder.py` | `build_dedup_key(fields: dict[str, str \| None]) -> str` |
| 3.1 | `retrieve/bm25_retriever.py` | `upsert_index(self, sample_id: int, freetext_concat: str, subject_kind: str) -> None` |
| 3.1 | `feature/entity_extractor.py` | `rebuild(self, conn: sqlite3.Connection) -> None` |
| 1.3 | `bootstrap/sqlite_schema.py` | `init_database(db_path: Path) -> sqlite3.Connection` |

---

## 3. 接口契约

### dedup/dedup_engine.py

```python
from __future__ import annotations
import sqlite3
from dataclasses import dataclass

@dataclass(frozen=True)
class IntakeResult:
    """入库结果。"""
    inserted: int
    overwritten: int
    skipped_conflict: int
    import_batch_id: str
    need_confirm: list[dict]  # 系统→人工覆盖需确认的行

@dataclass(frozen=True)
class SampleRow:
    """待入库的样本行（调用方组装）。"""
    row_index: int
    dedup_key: str
    subject_kind: str  # 'personal' | 'corporate'
    label_type: str | None
    label_info: str | None
    label_source: str  # 'human' | 'auto'
    source_file: str
    display_name: str | None
    legal_id: str | None
    bank_name: str | None
    account_no: str | None
    bank_serial_no: str | None
    timestamp_raw: str | None
    income: str | None
    expense: str | None
    balance: str | None
    counterparty_name: str | None
    freetext_concat: str
    org_mentions_json: str | None
    person_mentions_json: str | None
    net_amount: float | None
    balance_amount: float | None
    amount_bucket: str | None
    counterparty_hash: str | None

def generate_batch_id(seq: int = 0) -> str:
    """生成 import_batch_id，格式 YYYYMMDD_HHMMSS_序号。"""
    ...

def detect_label_conflict(conn: sqlite3.Connection, rows: list[SampleRow]) -> list[dict]:
    """标签编号冲突检测：同编号不同文字→返回冲突详情列表。"""
    ...

def ingest_samples(
    conn: sqlite3.Connection,
    rows: list[SampleRow],
    source_file: str,
    task_type: str,
    *,
    bm25_retriever=None,
    entity_extractor=None,
    force_overwrite_human: bool = False,
) -> IntakeResult:
    """核心入库流程：去重→revision_log→删老→插新→索引更新。

    force_overwrite_human=False时，系统auto覆盖human的行放入need_confirm不执行。
    """
    ...
```

### dedup/revision_log.py

```python
import sqlite3

def write_revision(
    conn: sqlite3.Connection,
    sample_id: int,
    import_batch_id: int,
    action: str,
    old_sample_json: str,
    old_label_type: str | None,
    old_label_info: str | None,
    old_label_source: str | None,
    new_label_type: str | None,
    new_label_info: str | None,
    new_label_source: str | None,
) -> int:
    """写入 sample_revision_log，返回 revision id。"""
    ...
```

### persistence/repo_samples.py

```python
import sqlite3
from typing import Any

def insert_sample(conn: sqlite3.Connection, data: dict[str, Any]) -> int:
    """插入单条样本，返回 sample id。"""
    ...

def get_sample_by_dedup_key(conn: sqlite3.Connection, dedup_key: str) -> dict | None:
    """按 dedup_key 查询，返回完整行 dict 或 None。"""
    ...

def delete_sample(conn: sqlite3.Connection, sample_id: int) -> None:
    """按 id 删除样本（级联删 entity_dict）。"""
    ...

def get_samples_by_batch(conn: sqlite3.Connection, batch_id: int) -> list[dict]:
    """按 import_batch_id 查询该批次所有样本。"""
    ...
```

### persistence/repo_entity_dict.py

```python
import sqlite3

def insert_entities(conn: sqlite3.Connection, sample_id: int, entities: list[dict]) -> None:
    """批量写入实体词条。entities: [{'entity_type': ..., 'entity_name': ...}]"""
    ...

def delete_by_sample(conn: sqlite3.Connection, sample_id: int) -> None:
    """删除指定样本的所有实体词条。"""
    ...
```

### persistence/repo_periodic_cache.py

```python
import sqlite3

def upsert_periodic(conn: sqlite3.Connection, account_no: str, counterparty_hash: str, **kwargs) -> None:
    """INSERT OR REPLACE periodic_cache 记录。"""
    ...

def get_periodic(conn: sqlite3.Connection, account_no: str, counterparty_hash: str) -> dict | None:
    """查询单条周期缓存。"""
    ...
```

### persistence/repo_task_history.py

```python
import sqlite3

def create_task(conn: sqlite3.Connection, import_batch_id: int, source_file: str, task_type: str) -> int:
    """创建 task_history 记录（status=None），返回 task_history_id。"""
    ...

def finish_task(conn: sqlite3.Connection, task_id: int, status: str, **counts) -> None:
    """更新 task 结束状态和统计字段。"""
    ...
```

### persistence/repo_decision_log.py

```python
import sqlite3

def insert_decision(conn: sqlite3.Connection, task_history_id: int, row_index: int, **fields) -> int:
    """写入 decision_log 单行，返回 id。"""
    ...

def get_decisions_by_task(conn: sqlite3.Connection, task_history_id: int) -> list[dict]:
    """按 task_history_id 查全部决策记录。"""
    ...
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 去重覆盖事务性 | 单条 dedup_key 在同一事务内 log→delete→insert | 保证不丢数据，WAL模式下性能可接受 | 批量操作中途失败需整批回滚 |
| 系统覆盖人工处理 | 默认不覆盖，返回 need_confirm 列表 | FR-DEDUP-05要求二次确认 | 调用方必须处理该列表，否则数据丢失 |
| old_sample_json 格式 | 整行 dict→json.dumps | §11要求完整快照，便于未来撤销 | 注意 REAL/None 序列化一致性 |
| 标签冲突检测时机 | ingest前独立调用 detect_label_conflict | 可让调用方决定跳过冲突行还是全部拒绝 | 两次调用间隔内可能有并发写入（单实例无此问题） |
| 索引增量更新 | 每条插入后调 bm25.upsert_index，批完成后 entity_extractor.rebuild | FTS5单条upsert高效；实体词典需全量rebuild | rebuild耗时需在批结束后一次调用 |

---

## 5. 验收标准

- [ ] 重复导入同 dedup_key 数据 → samples 表只有最新一条，sample_revision_log 有 overwrite 记录
- [ ] revision_log 的 old_sample_json 含被覆盖行的完整字段快照
- [ ] label_source='human' 的样本被 auto 覆盖时，force_overwrite_human=False → 该行出现在 need_confirm 列表
- [ ] label_source 按 PRD §6.12.1 三种场景正确赋值
- [ ] 同编号不同文字标签 → detect_label_conflict 返回冲突详情，ingest 跳过冲突行
- [ ] 入库后 `SELECT * FROM samples_fts WHERE samples_fts MATCH ?` 能命中新样本
- [ ] import_batches 表有对应 batch_id 记录，格式符合 YYYYMMDD_HHMMSS_序号
- [ ] task_history 有 status=SUCCESS 记录，total_rows 正确
- [ ] entity_dict 表含新样本的实体词条
- [ ] periodic_cache 被正确 upsert（有周期性对手方时）
- [ ] 所有 repo_*.py 函数对 None/空值字段无异常

---

## 6. 测试要点

- 空库首次入库 → 正常插入，revision_log 无记录
- 同 dedup_key 二次入库 → 覆盖成功，revision_log action='overwrite'
- auto 覆盖 human（force=False）→ need_confirm 非空，samples 表未变
- auto 覆盖 human（force=True）→ 覆盖执行，revision_log 记录新旧 label_source
- 标签编号冲突 → 返回冲突行列表，无冲突行正常入库
- import_batch_id 序号递增（同秒内多批次）
- FTS5 索引包含新入库样本的 freetext_concat
- 批量入库中途 DB 异常 → 整批回滚，无脏数据
- entity_dict 级联删除（覆盖旧样本时旧实体被清除）
- periodic_cache upsert 幂等（重复写入不报错）

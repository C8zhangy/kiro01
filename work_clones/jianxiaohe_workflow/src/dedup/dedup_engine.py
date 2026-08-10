"""去重引擎与样本入库核心模块。"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from src.dedup.revision_log import write_revision
from src.persistence.repo_entity_dict import delete_by_sample, insert_entities
from src.persistence.repo_periodic_cache import upsert_periodic
from src.persistence.repo_samples import (
    delete_sample,
    get_sample_by_dedup_key,
    insert_sample,
)
from src.persistence.repo_task_history import create_task, finish_task

logger = logging.getLogger(__name__)

_TS_FMT = "%Y-%m-%d %H:%M:%S"
_BATCH_FMT = "%Y%m%d_%H%M%S"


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
    """生成 import_batch_id，格式 YYYYMMDD_HHMMSS_序号。

    Args:
        seq: 同秒内的序号，默认 0。

    Returns:
        格式为 YYYYMMDD_HHMMSS_NNN 的字符串。
    """
    ts = datetime.now().strftime(_BATCH_FMT)
    return f"{ts}_{seq:03d}"


_batch_counter: int = 0


def _next_batch_id() -> str:
    """生成全局唯一 batch_id（同进程内序号递增）。"""
    global _batch_counter  # noqa: PLW0603
    _batch_counter += 1
    return generate_batch_id(_batch_counter)


def detect_label_conflict(
    conn: sqlite3.Connection, rows: list[SampleRow]
) -> list[dict]:
    """标签编号冲突检测：同编号不同文字→返回冲突详情列表。

    排除同 dedup_key 的覆盖场景（覆盖自身不算冲突）。
    使用批量查询优化，避免逐行 SELECT。

    Args:
        conn: 数据库连接。
        rows: 待入库行列表。

    Returns:
        冲突详情列表，每项含 row_index / label_type / label_info / existing_label_info。
    """
    # 收集所有有 label 的行，按 label_type 分组
    labeled_rows = [(i, row) for i, row in enumerate(rows) if row.label_type and row.label_info]
    if not labeled_rows:
        return []

    # 批量获取数据库中已有的 label_type → label_info 映射
    label_types = list({row.label_type for _, row in labeled_rows})
    placeholders = ",".join("?" * len(label_types))
    existing_map: dict[str, set[tuple[str, str]]] = {}  # label_type → set of (label_info, dedup_key)
    cursor = conn.execute(
        f"SELECT label_type, label_info, dedup_key FROM samples WHERE label_type IN ({placeholders})",
        label_types,
    )
    for lt, li, dk in cursor:
        existing_map.setdefault(lt, set()).add((li, dk))

    conflicts: list[dict] = []
    for _, row in labeled_rows:
        entries = existing_map.get(row.label_type)
        if not entries:
            continue
        # 查找同 label_type 但不同 label_info 且不同 dedup_key 的记录
        for existing_info, existing_dk in entries:
            if existing_info != row.label_info and existing_dk != row.dedup_key:
                conflicts.append(
                    {
                        "row_index": row.row_index,
                        "label_type": row.label_type,
                        "label_info": row.label_info,
                        "existing_label_info": existing_info,
                    }
                )
                break  # 一个冲突就够了

    if conflicts:
        logger.warning("检测到 %d 行标签冲突", len(conflicts))
    return conflicts


def _row_to_db_dict(row: SampleRow, import_batch_id_int: int) -> dict:
    """将 SampleRow 转为 samples 表插入字典。"""
    return {
        "import_batch_id": import_batch_id_int,
        "source_file": row.source_file,
        "row_index": row.row_index,
        "display_name": row.display_name,
        "legal_id": row.legal_id,
        "subject_kind": row.subject_kind,
        "dedup_key": row.dedup_key,
        "bank_name": row.bank_name,
        "account_no": row.account_no,
        "bank_serial_no": row.bank_serial_no,
        "timestamp_raw": row.timestamp_raw,
        "income": row.income,
        "expense": row.expense,
        "balance": row.balance,
        "counterparty_name": row.counterparty_name,
        "freetext_concat": row.freetext_concat,
        "org_mentions_json": row.org_mentions_json,
        "person_mentions_json": row.person_mentions_json,
        "net_amount": row.net_amount,
        "balance_amount": row.balance_amount,
        "amount_bucket": row.amount_bucket,
        "counterparty_hash": row.counterparty_hash,
        "label_type": row.label_type,
        "label_info": row.label_info,
        "label_source": row.label_source,
    }


def _process_one(
    conn: sqlite3.Connection,
    row: SampleRow,
    import_batch_id_int: int,
    batch_id_str: str,
    force_overwrite_human: bool,
    need_confirm: list[dict],
    bm25_retriever,
    entity_extractor,
) -> str:
    """处理单行：去重→revision_log→删老→插新→索引更新。

    Returns:
        'inserted' | 'overwritten' | 'pending_confirm'
    """
    existing = get_sample_by_dedup_key(conn, row.dedup_key)

    if existing:
        old_source = existing.get("label_source")
        # 系统覆盖人工：需确认
        if old_source == "human" and row.label_source == "auto" and not force_overwrite_human:
            need_confirm.append(
                {
                    "row_index": row.row_index,
                    "dedup_key": row.dedup_key,
                    "existing_label_source": old_source,
                    "new_label_source": row.label_source,
                }
            )
            logger.info("auto覆盖human待确认 row=%d dedup_key=%.16s", row.row_index, row.dedup_key)
            return "pending_confirm"

        # 写 revision_log
        write_revision(
            conn,
            sample_id=existing["id"],
            import_batch_id=import_batch_id_int,
            action="overwrite",
            old_sample_json=json.dumps(existing, ensure_ascii=False, default=str),
            old_label_type=existing.get("label_type"),
            old_label_info=existing.get("label_info"),
            old_label_source=existing.get("label_source"),
            new_label_type=row.label_type,
            new_label_info=row.label_info,
            new_label_source=row.label_source,
        )
        delete_sample(conn, existing["id"])
        outcome = "overwritten"
    else:
        outcome = "inserted"

    db_dict = _row_to_db_dict(row, import_batch_id_int)
    new_id = insert_sample(conn, db_dict)

    # FTS5 增量更新
    if bm25_retriever is not None:
        try:
            bm25_retriever.upsert_index(new_id, row.freetext_concat, row.subject_kind)
        except Exception:
            logger.exception("bm25 upsert_index 失败 sample_id=%d", new_id)
            raise

    # periodic_cache upsert
    if row.account_no and row.counterparty_hash:
        upsert_periodic(
            conn,
            account_no=row.account_no,
            counterparty_hash=row.counterparty_hash,
            last_ts=row.timestamp_raw or datetime.now().strftime(_TS_FMT),
        )

    return outcome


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

    force_overwrite_human=False 时，系统 auto 覆盖 human 的行放入 need_confirm 不执行。

    Args:
        conn: 数据库连接（调用方负责事务管理）。
        rows: 待入库行列表。
        source_file: 来源文件路径。
        task_type: 任务类型。
        bm25_retriever: BM25Retriever 实例，可为 None。
        entity_extractor: EntityExtractor 实例，可为 None。
        force_overwrite_human: True 时强制覆盖 human 标注。

    Returns:
        IntakeResult 入库统计。
    """
    batch_id_str = _next_batch_id()
    need_confirm: list[dict] = []
    inserted = overwritten = skipped_conflict = 0

    # 冲突检测
    conflicts = detect_label_conflict(conn, rows)
    conflict_indices = {c["row_index"] for c in conflicts}

    try:
        with conn:
            # 创建 import_batches 记录
            cur = conn.execute(
                "INSERT INTO import_batches (batch_id, source_file, task_type)"
                " VALUES (?, ?, ?)",
                (batch_id_str, source_file, task_type),
            )
            import_batch_id_int: int = cur.lastrowid  # type: ignore[assignment]

            task_id = create_task(conn, import_batch_id_int, source_file, task_type)

            for row_idx, row in enumerate(rows):
                if row.row_index in conflict_indices:
                    skipped_conflict += 1
                    continue

                outcome = _process_one(
                    conn, row, import_batch_id_int, batch_id_str,
                    force_overwrite_human, need_confirm, bm25_retriever, entity_extractor,
                )
                if outcome == "inserted":
                    inserted += 1
                elif outcome == "overwritten":
                    overwritten += 1

                if (row_idx + 1) % 1000 == 0:
                    logger.info(
                        "入库进度 %d/%d (%.0f%%) inserted=%d overwritten=%d skipped=%d",
                        row_idx + 1, len(rows), (row_idx + 1) / len(rows) * 100,
                        inserted, overwritten, skipped_conflict,
                    )

            # 更新 import_batches sample_count
            conn.execute(
                "UPDATE import_batches SET sample_count = ? WHERE id = ?",
                (inserted + overwritten, import_batch_id_int),
            )

            finish_task(
                conn,
                task_id,
                "SUCCESS",
                total_rows=len(rows),
                pending_rows=len(need_confirm),
            )

        # 批完成后 entity_extractor rebuild（事务外）
        if entity_extractor is not None:
            try:
                entity_extractor.rebuild(conn)
            except Exception:
                logger.exception("entity_extractor.rebuild 失败")
                raise

    except Exception:
        logger.exception("ingest_samples 失败，整批回滚 source_file=%s", source_file)
        raise

    logger.info(
        "ingest_samples 完成 batch=%s inserted=%d overwritten=%d skipped=%d need_confirm=%d",
        batch_id_str, inserted, overwritten, skipped_conflict, len(need_confirm),
    )
    return IntakeResult(
        inserted=inserted,
        overwritten=overwritten,
        skipped_conflict=skipped_conflict,
        import_batch_id=batch_id_str,
        need_confirm=need_confirm,
    )

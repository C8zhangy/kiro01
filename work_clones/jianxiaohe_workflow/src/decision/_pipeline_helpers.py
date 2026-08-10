"""Pipeline 内部辅助函数（特征构建、候选查询、SampleRow 构建）。"""
from __future__ import annotations

import hashlib
import logging
import sqlite3

from src.feature.feature_row import FeatureRow
from src.retrieve.rrf_fuser import RetrievalHit, fuse_rrf
from src.retrieve.topk_voter import CandidateSample

logger = logging.getLogger(__name__)


def is_cold_start(conn: sqlite3.Connection) -> bool:
    """检查 samples 表是否为空。

    Args:
        conn: 数据库连接。

    Returns:
        True 表示冷启动（0 样本）。
    """
    row = conn.execute("SELECT COUNT(*) FROM samples").fetchone()
    count = row[0] if row else 0
    # 诊断日志：确认连接的数据库路径和 samples 行数
    try:
        db_path_row = conn.execute("PRAGMA database_list").fetchone()
        logger.info("is_cold_start: db=%s, samples count=%d", db_path_row[2] if db_path_row else "unknown", count)
    except Exception:
        logger.info("is_cold_start: samples count=%d", count)
    return count == 0


def build_freetext_cache_key(feature: FeatureRow) -> str:
    """基于 freetext 内容生成缓存键（SHA-256 前 16 位）。

    Args:
        feature: 特征行。

    Returns:
        16 位 hex 字符串。
    """
    return hashlib.sha256(feature.freetext_concat.encode("utf-8")).hexdigest()[:16]


def build_feature(row: dict, col_map: dict, subject_kind: str, account_no: str) -> FeatureRow:
    """从行数据组装 FeatureRow（排除 label 字段避免污染 freetext）。

    Args:
        row: 原始行字典。
        col_map: 列角色映射 {role: col_key}。
        subject_kind: 户类。
        account_no: 账号。

    Returns:
        FeatureRow 实例。
    """
    from src.feature.cell_type_probe import probe_cell_type
    from src.feature.freetext_builder import build_freetext_concat
    from src.feature.counterparty_hash import compute_counterparty_hash
    from src.feature.amount_bucket import bucket_amount

    _LABEL_ROLES = {"label_type", "label_info"}
    tx_keys = [v for k, v in col_map.items() if k not in _LABEL_ROLES and v in row]
    values = [row[k] for k in tx_keys]
    cell_types = [probe_cell_type(v) for v in values]
    freetext = build_freetext_concat(values, cell_types)

    cp_name = row.get(col_map.get("counterparty_name", "")) if col_map.get("counterparty_name") else None
    cp_account = row.get(col_map.get("counterparty_account", "")) if col_map.get("counterparty_account") else None
    cp_hash = compute_counterparty_hash(cp_account, None, cp_name)

    raw_amount = row.get(col_map.get("amount", ""), 0) if col_map.get("amount") else 0
    try:
        net_amount = float(str(raw_amount).replace(",", "")) if raw_amount else 0.0
    except (ValueError, TypeError):
        net_amount = 0.0
    bucket_id, net_log = bucket_amount(net_amount)

    return FeatureRow(
        freetext_concat=freetext,
        entity_hits=[],
        counterparty_hash=cp_hash,
        amount_bucket=bucket_id,
        net_amount_log=net_log,
        cell_types=cell_types,
    )


def fetch_candidates(
    conn: sqlite3.Connection,
    rrf_hits: list[RetrievalHit],
) -> list[CandidateSample]:
    """从 DB 查出 RRF 候选的标签信息，组装 CandidateSample 列表。

    Args:
        conn: 数据库连接。
        rrf_hits: RRF 融合结果（按分数降序，sample_id 为 int）。

    Returns:
        CandidateSample 列表（保持 rrf_hits 顺序）。
    """
    if not rrf_hits:
        return []
    ids = [h.sample_id for h in rrf_hits]
    placeholders = ",".join("?" * len(ids))
    rows = conn.execute(
        f"SELECT id, label_type, label_info, label_source, counterparty_name, freetext_concat"
        f" FROM samples WHERE id IN ({placeholders})",
        ids,
    ).fetchall()
    row_map = {r[0]: r for r in rows}
    result = []
    for hit in rrf_hits:
        r = row_map.get(hit.sample_id)
        if r is None:
            continue
        result.append(CandidateSample(
            sample_id=str(hit.sample_id),
            rrf_score=hit.score,
            label_type=r[1],
            label_info=r[2],
            label_source=r[3] or "auto",
            counterparty_name=r[4],
            freetext_concat=r[5],
        ))
    return result


def retrieve_and_fuse(
    conn: sqlite3.Connection,
    feature: FeatureRow,
    subject_kind: str,
    account_no: str,
    bm25_retriever: "BM25Retriever | None",
    entity_retriever: "EntityRetriever | None",
    periodic_retriever: "PeriodicRetriever | None",
) -> tuple[list[RetrievalHit], list[CandidateSample]]:
    """执行三路检索 + RRF 融合，返回 (rrf_hits, candidates)。

    Args:
        conn: 数据库连接。
        feature: 特征行。
        subject_kind: 户类。
        account_no: 账号。
        bm25_retriever: BM25Retriever 实例（可为 None）。
        entity_retriever: EntityRetriever 实例（可为 None）。
        periodic_retriever: PeriodicRetriever 实例（可为 None）。

    Returns:
        (rrf_hits, candidates) 元组。
    """
    channels: dict[str, list[RetrievalHit]] = {}

    if bm25_retriever is not None:
        hits = bm25_retriever.query(feature.freetext_concat, subject_kind)
        channels["bm25"] = [RetrievalHit(sample_id=str(h.sample_id), score=h.bm25_score) for h in hits]
    else:
        channels["bm25"] = []

    if entity_retriever is not None:
        hits = entity_retriever.query(feature.counterparty_hash, feature.entity_hits, subject_kind)
        channels["entity"] = [RetrievalHit(sample_id=str(h.sample_id), score=h.score) for h in hits]
    else:
        channels["entity"] = []

    if periodic_retriever is not None:
        hits = periodic_retriever.query(account_no, feature.counterparty_hash, subject_kind)
        channels["periodic"] = [RetrievalHit(sample_id=str(h.sample_id), score=h.score) for h in hits]
    else:
        channels["periodic"] = []

    rrf_result = fuse_rrf(channels)
    int_hits = [RetrievalHit(sample_id=int(h.sample_id), score=h.score) for h in rrf_result.candidates]
    candidates = fetch_candidates(conn, int_hits)
    return rrf_result.candidates, candidates


def _build_dedup_key_from_fields(
    ts_raw, raw_amount, cp_name, cp_account, serial_no, balance_val, freetext: str,
) -> str:
    """从字段值构建去重键。"""
    from src.dedup.dedup_key_builder import build_dedup_key
    return build_dedup_key({
        "date": str(ts_raw) if ts_raw else None,
        "amount": str(raw_amount) if raw_amount else None,
        "counterparty_name": str(cp_name) if cp_name else None,
        "counterparty_account": str(cp_account) if cp_account else None,
        "bank_serial_no": str(serial_no) if serial_no else None,
        "transaction_type": None,
        "balance": str(balance_val) if balance_val else None,
        "remark": freetext or None,
    })


def _make_sample_row(
    idx: int, dedup_key: str, subject_kind: str, account_no: str, source_file: str,
    label_type, label_info, serial_no, ts_raw, income, expense, balance_val,
    cp_name, freetext: str, net_amount: float, bucket_id, cp_hash,
) -> "SampleRow":
    """构造 SampleRow 数据对象。"""
    from src.dedup.dedup_engine import SampleRow
    return SampleRow(
        row_index=idx, dedup_key=dedup_key, subject_kind=subject_kind,
        label_type=str(label_type) if label_type else None,
        label_info=str(label_info) if label_info else None,
        label_source="human", source_file=source_file,
        display_name=None, legal_id=None, bank_name=None,
        account_no=account_no or None,
        bank_serial_no=str(serial_no) if serial_no else None,
        timestamp_raw=str(ts_raw) if ts_raw else None,
        income=str(income) if income else None,
        expense=str(expense) if expense else None,
        balance=str(balance_val) if balance_val else None,
        counterparty_name=str(cp_name) if cp_name else None,
        freetext_concat=freetext,
        org_mentions_json=None, person_mentions_json=None,
        net_amount=net_amount, balance_amount=None,
        amount_bucket=str(bucket_id),
        counterparty_hash=cp_hash or None,
    )


def build_sample_row_from_raw(
    idx: int,
    row: dict,
    col_map: dict,
    subject_kind: str,
    account_no: str,
    source_file: str,
) -> "SampleRow":
    """从原始行字典构建 SampleRow。"""
    from src.feature.amount_bucket import bucket_amount

    def _get(role: str):
        key = col_map.get(role, "")
        return row.get(key) if key else None

    feature = build_feature(row, col_map, subject_kind, account_no)
    raw_amount = _get("amount") or 0
    try:
        net_amount = float(str(raw_amount).replace(",", "")) if raw_amount else 0.0
    except (ValueError, TypeError):
        net_amount = 0.0
    bucket_id, _ = bucket_amount(net_amount)

    ts_raw, cp_name = _get("date"), _get("counterparty_name")
    cp_account, serial_no = _get("counterparty_account"), _get("bank_serial_no")
    balance_val = _get("balance")
    dedup_key = _build_dedup_key_from_fields(
        ts_raw, raw_amount, cp_name, cp_account, serial_no, balance_val,
        feature.freetext_concat,
    )
    return _make_sample_row(
        idx, dedup_key, subject_kind, account_no, source_file,
        _get("label_type"), _get("label_info"), serial_no, ts_raw,
        _get("income"), _get("expense"), balance_val,
        cp_name, feature.freetext_concat, net_amount, bucket_id,
        feature.counterparty_hash,
    )




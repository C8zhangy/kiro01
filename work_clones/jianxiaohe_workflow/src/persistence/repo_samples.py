"""samples 表 CRUD 操作。"""
from __future__ import annotations

import logging
import sqlite3
from typing import Any

logger = logging.getLogger(__name__)


def _row_to_dict(cur: sqlite3.Cursor, row: tuple) -> dict:
    """将 cursor 行转为字典。"""
    return {desc[0]: row[i] for i, desc in enumerate(cur.description)}


def insert_sample(conn: sqlite3.Connection, data: dict[str, Any]) -> int:
    """插入单条样本，返回 sample id。

    Args:
        conn: 数据库连接。
        data: 字段字典，键对应 samples 表列名。

    Returns:
        新插入行的 id。
    """
    cols = ", ".join(data.keys())
    placeholders = ", ".join("?" * len(data))
    sql = f"INSERT INTO samples ({cols}) VALUES ({placeholders})"
    cur = conn.execute(sql, list(data.values()))
    sample_id = cur.lastrowid
    logger.debug("insert_sample id=%d dedup_key=%s", sample_id, data.get("dedup_key"))
    return sample_id  # type: ignore[return-value]


def get_sample_by_dedup_key(conn: sqlite3.Connection, dedup_key: str) -> dict | None:
    """按 dedup_key 查询，返回完整行 dict 或 None。

    Args:
        conn: 数据库连接。
        dedup_key: 去重键。

    Returns:
        行字典或 None。
    """
    cur = conn.execute("SELECT * FROM samples WHERE dedup_key = ?", (dedup_key,))
    row = cur.fetchone()
    if row is None:
        return None
    return _row_to_dict(cur, row)


def delete_sample(conn: sqlite3.Connection, sample_id: int) -> None:
    """按 id 删除样本（级联删 entity_dict）。

    Args:
        conn: 数据库连接。
        sample_id: 样本 id。
    """
    conn.execute("DELETE FROM samples WHERE id = ?", (sample_id,))
    logger.debug("delete_sample id=%d", sample_id)


def get_samples_by_batch(conn: sqlite3.Connection, batch_id: int) -> list[dict]:
    """按 import_batch_id 查询该批次所有样本。

    Args:
        conn: 数据库连接。
        batch_id: import_batches 表的 id。

    Returns:
        行字典列表。
    """
    cur = conn.execute("SELECT * FROM samples WHERE import_batch_id = ?", (batch_id,))
    rows = cur.fetchall()
    return [_row_to_dict(cur, r) for r in rows]

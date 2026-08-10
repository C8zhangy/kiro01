"""entity_dict 表操作。"""
from __future__ import annotations

import logging
import sqlite3

logger = logging.getLogger(__name__)


def insert_entities(
    conn: sqlite3.Connection, sample_id: int, entities: list[dict]
) -> None:
    """批量写入实体词条。

    Args:
        conn: 数据库连接。
        sample_id: 关联的样本 id。
        entities: [{'entity_type': ..., 'entity_name': ...}] 列表。
    """
    if not entities:
        return
    conn.executemany(
        "INSERT INTO entity_dict (sample_id, entity_type, entity_name) VALUES (?, ?, ?)",
        [(sample_id, e.get("entity_type"), e.get("entity_name")) for e in entities],
    )
    logger.debug("insert_entities sample_id=%d count=%d", sample_id, len(entities))


def delete_by_sample(conn: sqlite3.Connection, sample_id: int) -> None:
    """删除指定样本的所有实体词条。

    Args:
        conn: 数据库连接。
        sample_id: 样本 id。
    """
    conn.execute("DELETE FROM entity_dict WHERE sample_id = ?", (sample_id,))
    logger.debug("delete_by_sample sample_id=%d", sample_id)

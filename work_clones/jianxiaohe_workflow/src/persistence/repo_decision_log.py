"""decision_log 表写入。"""
from __future__ import annotations

import logging
import sqlite3

logger = logging.getLogger(__name__)


def insert_decision(
    conn: sqlite3.Connection, task_history_id: int, row_index: int, **fields
) -> int:
    """写入 decision_log 单行，返回 id。

    Args:
        conn: 数据库连接。
        task_history_id: 关联任务 id。
        row_index: 行号。
        **fields: 其余列（decision_level, label_type, label_info, confidence, trace_summary）。

    Returns:
        新建记录的 id。
    """
    data = {"task_history_id": task_history_id, "row_index": row_index, **fields}
    cols = ", ".join(data.keys())
    placeholders = ", ".join("?" * len(data))
    cur = conn.execute(
        f"INSERT INTO decision_log ({cols}) VALUES ({placeholders})",
        list(data.values()),
    )
    decision_id = cur.lastrowid
    logger.debug("insert_decision id=%d task=%d row=%d", decision_id, task_history_id, row_index)
    return decision_id  # type: ignore[return-value]


def get_decisions_by_task(
    conn: sqlite3.Connection, task_history_id: int
) -> list[dict]:
    """按 task_history_id 查全部决策记录。

    Args:
        conn: 数据库连接。
        task_history_id: 任务 id。

    Returns:
        行字典列表。
    """
    cur = conn.execute(
        "SELECT * FROM decision_log WHERE task_history_id = ?", (task_history_id,)
    )
    rows = cur.fetchall()
    return [{desc[0]: row[i] for i, desc in enumerate(cur.description)} for row in rows]

"""task_history 表写入。"""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime

logger = logging.getLogger(__name__)

_TS_FMT = "%Y-%m-%d %H:%M:%S"


def create_task(
    conn: sqlite3.Connection,
    import_batch_id: int,
    source_file: str,
    task_type: str,
) -> int:
    """创建 task_history 记录（status=None），返回 task_history_id。

    Args:
        conn: 数据库连接。
        import_batch_id: 关联批次 id。
        source_file: 来源文件路径。
        task_type: 任务类型（'classify' | 'intake'）。

    Returns:
        新建记录的 id。
    """
    start_time = datetime.now().strftime(_TS_FMT)
    cur = conn.execute(
        "INSERT INTO task_history (import_batch_id, source_file, task_type, start_time)"
        " VALUES (?, ?, ?, ?)",
        (import_batch_id, source_file, task_type, start_time),
    )
    task_id = cur.lastrowid
    logger.debug("create_task id=%d batch=%d", task_id, import_batch_id)
    return task_id  # type: ignore[return-value]


def finish_task(conn: sqlite3.Connection, task_id: int, status: str, **counts) -> None:
    """更新 task 结束状态和统计字段。

    Args:
        conn: 数据库连接。
        task_id: task_history id。
        status: 结束状态（'SUCCESS'|'FAILED'|'PARTIAL'|...）。
        **counts: 统计字段（total_rows, dsl_hits, l2_hits, pending_rows, error_message）。
    """
    end_time = datetime.now().strftime(_TS_FMT)
    sets = ["status = ?", "end_time = ?"]
    values: list = [status, end_time]
    allowed = {"total_rows", "dsl_hits", "l2_hits", "pending_rows", "error_message"}
    for k, v in counts.items():
        if k in allowed:
            sets.append(f"{k} = ?")
            values.append(v)
    values.append(task_id)
    conn.execute(
        f"UPDATE task_history SET {', '.join(sets)} WHERE id = ?", values
    )
    logger.debug("finish_task id=%d status=%s", task_id, status)

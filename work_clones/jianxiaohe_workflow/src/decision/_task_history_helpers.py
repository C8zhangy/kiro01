"""task_history 写入辅助函数（create/finish/resolve + decision_log）。"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime

logger = logging.getLogger(__name__)

_TS_FMT = "%Y-%m-%d %H:%M:%S"


def create_intake_task(conn: sqlite3.Connection, source_file: str) -> int:
    """在 task_history 中创建入库任务记录，返回 task_id。"""
    start_time = datetime.now().strftime(_TS_FMT)
    cur = conn.execute(
        "INSERT INTO task_history (source_file, task_type, start_time)"
        " VALUES (?, 'intake', ?)",
        (source_file, start_time),
    )
    task_id = cur.lastrowid
    logger.debug("create_intake_task id=%d", task_id)
    return task_id  # type: ignore[return-value]


def finish_intake_task(
    conn: sqlite3.Connection,
    task_id: int,
    status: str,
    total_rows: int,
    inserted: int,
    overwritten: int,
) -> None:
    """更新入库任务结束状态。"""
    end_time = datetime.now().strftime(_TS_FMT)
    conn.execute(
        "UPDATE task_history SET status=?, end_time=?, total_rows=?, dsl_hits=?, pending_rows=?"
        " WHERE id=?",
        (status, end_time, total_rows, inserted, overwritten, task_id),
    )
    logger.debug("finish_intake_task id=%d status=%s", task_id, status)


def create_classify_task(conn: sqlite3.Connection, source_file: str) -> int:
    """在 task_history 中创建分类任务记录，返回 task_id。"""
    start_time = datetime.now().strftime(_TS_FMT)
    cur = conn.execute(
        "INSERT INTO task_history (source_file, task_type, start_time)"
        " VALUES (?, 'classify', ?)",
        (source_file, start_time),
    )
    task_id = cur.lastrowid
    logger.debug("create_classify_task id=%d", task_id)
    return task_id  # type: ignore[return-value]


def finish_classify_task(
    conn: sqlite3.Connection,
    task_id: int,
    status: str,
    total_rows: int,
    labeled_count: int,
    blank_count: int,
) -> None:
    """更新分类任务结束状态。"""
    end_time = datetime.now().strftime(_TS_FMT)
    conn.execute(
        "UPDATE task_history SET status=?, end_time=?, total_rows=?, dsl_hits=?, pending_rows=?"
        " WHERE id=?",
        (status, end_time, total_rows, labeled_count, blank_count, task_id),
    )
    logger.debug("finish_classify_task id=%d status=%s", task_id, status)


def resolve_task_history_id(conn: sqlite3.Connection, task_id: str) -> int:
    """将 task_id 字符串解析为有效的 task_history id；不存在则自动创建。"""
    try:
        th_id = int(task_id)
        exists = conn.execute("SELECT id FROM task_history WHERE id=?", (th_id,)).fetchone()
        if exists is not None:
            return th_id
    except (ValueError, TypeError):
        pass
    th_id = create_classify_task(conn, "")
    conn.commit()
    return th_id


def write_decision_log(
    conn: sqlite3.Connection,
    task_history_id: int,
    row_index: int,
    decision: "RowDecision",
) -> None:
    """写入 decision_log 单行。"""
    from src.persistence.repo_decision_log import insert_decision
    trace = decision.trace
    trace_summary = json.dumps(
        {"level": trace.level, "topk_ids": list(trace.topk_ids)},
        ensure_ascii=False,
    )
    insert_decision(
        conn,
        task_history_id=task_history_id,
        row_index=row_index,
        decision_level=trace.level,
        label_type=decision.label or None,
        label_info=decision.info or None,
        confidence=decision.confidence,
        trace_summary=trace_summary,
    )

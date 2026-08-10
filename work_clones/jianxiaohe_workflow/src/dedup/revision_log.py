"""sample_revision_log 写入封装。"""
from __future__ import annotations

import logging
import sqlite3

logger = logging.getLogger(__name__)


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
    """写入 sample_revision_log，返回 revision id。

    Args:
        conn: 数据库连接。
        sample_id: 被修改的样本 id。
        import_batch_id: 当前批次 id。
        action: 操作类型（'overwrite' 等）。
        old_sample_json: 被覆盖行的完整 JSON 快照。
        old_label_type: 旧标签类型。
        old_label_info: 旧标签信息。
        old_label_source: 旧标签来源。
        new_label_type: 新标签类型。
        new_label_info: 新标签信息。
        new_label_source: 新标签来源。

    Returns:
        新建 revision 记录的 id。
    """
    cur = conn.execute(
        "INSERT INTO sample_revision_log"
        " (sample_id, import_batch_id, action, old_sample_json,"
        "  old_label_type, old_label_info, old_label_source,"
        "  new_label_type, new_label_info, new_label_source)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            sample_id, import_batch_id, action, old_sample_json,
            old_label_type, old_label_info, old_label_source,
            new_label_type, new_label_info, new_label_source,
        ),
    )
    revision_id = cur.lastrowid
    logger.debug(
        "write_revision id=%d sample_id=%d action=%s", revision_id, sample_id, action
    )
    return revision_id  # type: ignore[return-value]

"""periodic_cache 表操作。"""
from __future__ import annotations

import logging
import sqlite3

logger = logging.getLogger(__name__)


def upsert_periodic(
    conn: sqlite3.Connection, account_no: str, counterparty_hash: str, **kwargs
) -> None:
    """INSERT OR REPLACE periodic_cache 记录。

    Args:
        conn: 数据库连接。
        account_no: 账号。
        counterparty_hash: 对手方哈希。
        **kwargs: 其余列（last_ts, count_90d, amount_cv_90d, day_of_month_mode,
                  interval_days_median, is_periodic）。
    """
    data = {"account_no": account_no, "counterparty_hash": counterparty_hash, **kwargs}
    cols = ", ".join(data.keys())
    placeholders = ", ".join("?" * len(data))
    conn.execute(
        f"INSERT OR REPLACE INTO periodic_cache ({cols}) VALUES ({placeholders})",
        list(data.values()),
    )
    logger.debug(
        "upsert_periodic account_no=%s counterparty_hash=%s", account_no, counterparty_hash
    )


def get_periodic(
    conn: sqlite3.Connection, account_no: str, counterparty_hash: str
) -> dict | None:
    """查询单条周期缓存。

    Args:
        conn: 数据库连接。
        account_no: 账号。
        counterparty_hash: 对手方哈希。

    Returns:
        行字典或 None。
    """
    cur = conn.execute(
        "SELECT * FROM periodic_cache WHERE account_no = ? AND counterparty_hash = ?",
        (account_no, counterparty_hash),
    )
    row = cur.fetchone()
    if row is None:
        return None
    return {desc[0]: row[i] for i, desc in enumerate(cur.description)}

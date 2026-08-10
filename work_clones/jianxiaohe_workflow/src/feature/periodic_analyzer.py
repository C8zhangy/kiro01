"""周期性交易分析模块。"""
from __future__ import annotations

import logging
import sqlite3
import statistics
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# 周期判定阈值
_MIN_COUNT = 3
_INTERVAL_LOW = 25
_INTERVAL_HIGH = 35
_MAX_CV = 1.0


@dataclass(frozen=True)
class PeriodicResult:
    counterparty_hash: str
    same_pair_count_90d: int
    amount_cv_90d: float
    interval_days_median: float
    day_of_month_mode: int
    is_periodic: bool


def analyze_periodic(conn: sqlite3.Connection, file_id: str) -> list[PeriodicResult]:
    """对指定 file_id 的流水执行周期分析，结果写入 periodic_cache 并返回。

    Args:
        conn: SQLite 连接（已初始化 schema）。
        file_id: 对应 import_batches.batch_id 或 source_file 标识。

    Returns:
        每个 counterparty_hash 对应的 PeriodicResult 列表。
    """
    rows = _fetch_rows(conn, file_id)
    if not rows:
        logger.info("analyze_periodic: file_id=%s 无流水记录", file_id)
        return []

    # 按 counterparty_hash 分组
    groups: dict[str, list[tuple[str, float]]] = {}
    for cp_hash, ts_raw, net_amount in rows:
        if not cp_hash:
            continue
        groups.setdefault(cp_hash, []).append((ts_raw, net_amount or 0.0))

    results: list[PeriodicResult] = []
    for cp_hash, entries in groups.items():
        result = _compute_result(cp_hash, entries)
        results.append(result)

    _upsert_cache(conn, results)
    logger.info("analyze_periodic: file_id=%s 写入 %d 条 periodic_cache", file_id, len(results))
    return results


def _fetch_rows(
    conn: sqlite3.Connection, file_id: str
) -> list[tuple[str, str, float]]:
    """查询指定文件的流水行（counterparty_hash, timestamp_raw, net_amount）。"""
    sql = """
        SELECT s.counterparty_hash, s.timestamp_raw, s.net_amount
        FROM samples s
        JOIN import_batches b ON s.import_batch_id = b.id
        WHERE b.batch_id = ? OR b.source_file = ?
        ORDER BY s.timestamp_raw
    """
    cursor = conn.execute(sql, (file_id, file_id))
    return cursor.fetchall()


def _compute_result(cp_hash: str, entries: list[tuple[str, float]]) -> PeriodicResult:
    """计算单个对手方的周期特征。"""
    count = len(entries)
    amounts = [amt for _, amt in entries]

    # 金额变异系数
    if count >= 2 and statistics.mean(amounts) != 0:
        try:
            cv = statistics.stdev(amounts) / abs(statistics.mean(amounts))
        except statistics.StatisticsError:
            cv = 0.0
    else:
        cv = 0.0

    # 日期解析与间隔计算
    dates = _parse_dates([ts for ts, _ in entries])
    dates.sort()

    intervals: list[float] = []
    days_of_month: list[int] = []
    for d in dates:
        days_of_month.append(d)
    for i in range(1, len(dates)):
        intervals.append(float(dates[i] - dates[i - 1]))

    interval_median = statistics.median(intervals) if intervals else 0.0
    dom_mode = _mode_or_zero(days_of_month)

    is_periodic = (
        count >= _MIN_COUNT
        and _INTERVAL_LOW <= interval_median <= _INTERVAL_HIGH
        and cv <= _MAX_CV
    )

    return PeriodicResult(
        counterparty_hash=cp_hash,
        same_pair_count_90d=count,
        amount_cv_90d=round(cv, 6),
        interval_days_median=round(interval_median, 2),
        day_of_month_mode=dom_mode,
        is_periodic=is_periodic,
    )


def _parse_dates(ts_list: list[str]) -> list[int]:
    """将 timestamp_raw 解析为距 epoch 的天数（简化：仅取日期部分做差）。"""
    import re
    from datetime import date

    days: list[int] = []
    pattern = re.compile(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})")
    epoch = date(1970, 1, 1)
    for ts in ts_list:
        if not ts:
            continue
        m = pattern.search(ts)
        if m:
            try:
                d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                days.append((d - epoch).days)
            except ValueError:
                logger.warning("_parse_dates: 无效日期 %s", ts)
    return days


def _mode_or_zero(values: list[int]) -> int:
    """返回众数，空列表返回 0。"""
    if not values:
        return 0
    return max(set(values), key=values.count)


def _upsert_cache(conn: sqlite3.Connection, results: list[PeriodicResult]) -> None:
    """将结果写入 periodic_cache（INSERT OR REPLACE）。"""
    sql = """
        INSERT OR REPLACE INTO periodic_cache
            (account_no, counterparty_hash, last_ts, count_90d,
             amount_cv_90d, day_of_month_mode, interval_days_median, is_periodic)
        VALUES ('', ?, datetime('now'), ?, ?, ?, ?, ?)
    """
    with conn:
        conn.executemany(
            sql,
            [
                (
                    r.counterparty_hash,
                    r.same_pair_count_90d,
                    r.amount_cv_90d,
                    r.day_of_month_mode,
                    r.interval_days_median,
                    1 if r.is_periodic else 0,
                )
                for r in results
            ],
        )

"""周期召回通道：通过 (account_no, counterparty_hash) 查历史周期匹配。"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)

_AUTO_SCORE_FACTOR = 0.7


@dataclass(frozen=True)
class PeriodicHit:
    """单条周期通道召回结果。"""

    sample_id: int
    rank: int
    score: float
    label_source: str  # 'human' | 'auto'


class PeriodicRetriever:
    """周期召回通道：通过 (account_no, counterparty_hash) 查历史周期匹配。"""

    def __init__(self, db_path: Path, conn: sqlite3.Connection | None = None) -> None:
        """初始化，接受可选连接（测试用）。

        Args:
            db_path: 数据库文件路径。
            conn: 可选，传入已有连接（测试用）；为 None 时自动打开。
        """
        self._db_path = Path(db_path)
        self._conn: sqlite3.Connection = (
            conn if conn is not None
            else sqlite3.connect(str(self._db_path), check_same_thread=False)
        )

    def query(
        self,
        account_no: str,
        counterparty_hash: str,
        subject_kind: str,
        top_k: int = 30,
    ) -> List[PeriodicHit]:
        """周期召回。

        - account_no 或 counterparty_hash 为空时返回空列表
        - 查 periodic_cache 获取匹配的 (account_no, counterparty_hash) 对
        - 再查 samples 表获取同 counterparty_hash 的历史样本
        - 户类硬隔离：仅返回 subject_kind 匹配的样本
        - label_source='auto' 的结果 score 乘 0.7
        - 按 count_90d 降序排序作为相关性分数
        """
        if not account_no or not counterparty_hash:
            return []

        cache_row = self._lookup_periodic_cache(account_no, counterparty_hash)
        if cache_row is None:
            return []

        count_90d, _ = cache_row
        base_score = float(max(count_90d, 1))

        sample_rows = self._fetch_samples_by_counterparty(
            counterparty_hash, subject_kind, top_k
        )
        if not sample_rows:
            return []

        hits: list[PeriodicHit] = []
        for i, (sid, ls) in enumerate(sample_rows[:top_k]):
            ls = ls or ""
            score = base_score * _AUTO_SCORE_FACTOR if ls == "auto" else base_score
            hits.append(PeriodicHit(sample_id=sid, rank=i + 1, score=score, label_source=ls))

        return hits

    def _lookup_periodic_cache(
        self, account_no: str, counterparty_hash: str
    ) -> tuple[int, float] | None:
        """查 periodic_cache，返回 (count_90d, interval_days_median) 或 None。"""
        sql = (
            "SELECT count_90d, interval_days_median FROM periodic_cache"
            " WHERE account_no = ? AND counterparty_hash = ?"
        )
        try:
            row = self._conn.execute(sql, (account_no, counterparty_hash)).fetchone()
        except sqlite3.Error as exc:
            logger.error("_lookup_periodic_cache 失败：%s", exc)
            raise
        if row is None:
            return None
        count_90d = int(row[0]) if row[0] is not None else 0
        interval = float(row[1]) if row[1] is not None else 0.0
        return (count_90d, interval)

    def _fetch_samples_by_counterparty(
        self, counterparty_hash: str, subject_kind: str, top_k: int
    ) -> list[tuple[int, str]]:
        """查 samples 表获取同 counterparty_hash + subject_kind 的样本。"""
        sql = (
            "SELECT id, label_source FROM samples"
            " WHERE counterparty_hash = ? AND subject_kind = ?"
            " LIMIT ?"
        )
        try:
            return self._conn.execute(sql, (counterparty_hash, subject_kind, top_k)).fetchall()
        except sqlite3.Error as exc:
            logger.error("_fetch_samples_by_counterparty 失败：%s", exc)
            raise

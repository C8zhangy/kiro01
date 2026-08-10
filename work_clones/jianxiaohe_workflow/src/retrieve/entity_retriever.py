"""实体召回通道：通过 counterparty_hash 和 org_mentions 匹配历史样本。"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)

_AUTO_SCORE_FACTOR = 0.7
_COUNTERPARTY_SCORE = 1.0
_ORG_MENTION_SCORE = 0.8
_MAX_ORG_MENTIONS = 50  # 限制 IN 参数数量


@dataclass(frozen=True)
class EntityHit:
    """单条实体通道召回结果。"""

    sample_id: int
    rank: int
    score: float
    label_source: str  # 'human' | 'auto'
    match_type: str    # 'counterparty' | 'org_mention'


class EntityRetriever:
    """实体召回通道：通过 counterparty_hash 和 org_mentions 匹配历史样本。"""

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
        counterparty_hash: str,
        org_mentions: List[str],
        subject_kind: str,
        top_k: int = 30,
    ) -> List[EntityHit]:
        """实体召回。

        - counterparty_hash 为空且 org_mentions 为空时返回空列表
        - 户类硬隔离：仅返回 subject_kind 匹配的样本
        - label_source='auto' 的结果 score 乘 0.7
        - counterparty_hash 精确匹配优先于 org_mention 匹配
        """
        if not counterparty_hash and not org_mentions:
            return []

        # {sample_id: (base_score, label_source, match_type)}
        merged: dict[int, tuple[float, str, str]] = {}

        if counterparty_hash:
            for sid, ls in self._query_by_counterparty(counterparty_hash, subject_kind):
                merged[sid] = (_COUNTERPARTY_SCORE, ls or "", "counterparty")

        if org_mentions:
            for sid, ls in self._query_by_org_mentions(org_mentions, subject_kind):
                if sid not in merged:
                    merged[sid] = (_ORG_MENTION_SCORE, ls or "", "org_mention")
                # 若已被 counterparty 命中，保留更高分，不覆盖

        if not merged:
            return []

        scored: list[tuple[float, int, str, str]] = []
        for sid, (base_score, ls, mtype) in merged.items():
            score = base_score * _AUTO_SCORE_FACTOR if ls == "auto" else base_score
            scored.append((score, sid, ls, mtype))

        scored.sort(key=lambda x: -x[0])
        return [
            EntityHit(sample_id=sid, rank=i + 1, score=sc, label_source=ls, match_type=mt)
            for i, (sc, sid, ls, mt) in enumerate(scored[:top_k])
        ]

    def _query_by_counterparty(
        self, counterparty_hash: str, subject_kind: str
    ) -> list[tuple[int, str]]:
        """按 counterparty_hash 查 samples 表，返回 (sample_id, label_source)。"""
        sql = (
            "SELECT id, label_source FROM samples"
            " WHERE counterparty_hash = ? AND subject_kind = ?"
        )
        try:
            return self._conn.execute(sql, (counterparty_hash, subject_kind)).fetchall()
        except sqlite3.Error as exc:
            logger.error("_query_by_counterparty 失败：%s", exc)
            raise

    def _query_by_org_mentions(
        self, org_mentions: List[str], subject_kind: str
    ) -> list[tuple[int, str]]:
        """按 org_mentions 查 entity_dict JOIN samples，返回 (sample_id, label_source)。"""
        limited = org_mentions[:_MAX_ORG_MENTIONS]
        placeholders = ",".join("?" * len(limited))
        sql = (
            f"SELECT s.id, s.label_source FROM entity_dict ed"
            f" JOIN samples s ON s.id = ed.sample_id"
            f" WHERE ed.entity_name IN ({placeholders}) AND s.subject_kind = ?"
        )
        try:
            return self._conn.execute(sql, (*limited, subject_kind)).fetchall()
        except sqlite3.Error as exc:
            logger.error("_query_by_org_mentions 失败：%s", exc)
            raise

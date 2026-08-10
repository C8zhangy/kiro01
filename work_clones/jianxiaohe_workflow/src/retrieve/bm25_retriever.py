"""BM25 检索通道：基于 SQLite FTS5 + jieba 分词。"""
from __future__ import annotations

import logging
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)

_AUTO_SCORE_FACTOR = 0.7


@dataclass(frozen=True)
class BM25Hit:
    """单条 BM25 召回结果。"""

    sample_id: int
    rank: int
    bm25_score: float
    label_source: str  # 'human' | 'auto'


def _preload_jieba_async() -> threading.Thread:
    """后台线程加载 jieba 词典，不阻塞主线程。"""
    import jieba  # noqa: PLC0415

    def _load() -> None:
        jieba.initialize()
        logger.debug("jieba 词典预加载完成")

    t = threading.Thread(target=_load, daemon=True, name="jieba-preload")
    t.start()
    return t


class BM25Retriever:
    """基于 FTS5 的 BM25 检索器。"""

    def __init__(
        self,
        db_path: Path,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        """初始化检索器，启动 jieba 异步预加载。

        Args:
            db_path: 数据库文件路径。
            conn: 可选，传入已有连接（测试用）；为 None 时自动打开。
        """
        self._db_path = Path(db_path)
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection = (
            conn if conn is not None
            else sqlite3.connect(str(self._db_path), check_same_thread=False)
        )
        self._jieba_thread = _preload_jieba_async()

    def _ensure_jieba_loaded(self) -> None:
        """等待 jieba 预加载完成（内部调用）。"""
        self._jieba_thread.join()

    def tokenize(self, text: str) -> str:
        """jieba 分词，空格连接，供写入 FTS5 和查询使用。"""
        import jieba  # noqa: PLC0415

        self._ensure_jieba_loaded()
        return " ".join(jieba.cut(text, cut_all=False))

    def _build_fts_query(self, freetext_concat: str) -> str | None:
        """将原始文本分词并构建 FTS5 MATCH 查询串。

        Returns:
            FTS5 查询串，或 None（文本为空/分词结果为空）。
        """
        if not freetext_concat or not freetext_concat.strip():
            return None
        tokenized = self.tokenize(freetext_concat)
        if not tokenized.strip():
            return None
        safe_query = " ".join(
            f'"{w.replace(chr(34), "")}"' for w in tokenized.split() if w
        )
        return safe_query or None

    def _fetch_fts_rows(self, safe_query: str, top_k: int) -> dict[int, float]:
        """执行 FTS5 MATCH 查询，返回 {rowid: rank} 字典。"""
        sql = (
            "SELECT rowid, rank FROM samples_fts"
            " WHERE samples_fts MATCH ? ORDER BY rank LIMIT ?"
        )
        try:
            with self._lock:
                rows = self._conn.execute(sql, (safe_query, top_k)).fetchall()
        except sqlite3.OperationalError as exc:
            logger.error("BM25 FTS5 查询失败：%s | query=%s", exc, safe_query)
            raise
        return {rowid: rank for rowid, rank in rows}

    def _fetch_sample_meta(
        self, rowid_rank: dict[int, float], subject_kind: str
    ) -> list[tuple[int, str]]:
        """按 rowid 集合查 samples 表，过滤 subject_kind，返回 (id, label_source) 列表。"""
        placeholders = ",".join("?" * len(rowid_rank))
        sql = (
            f"SELECT id, label_source FROM samples"
            f" WHERE id IN ({placeholders}) AND subject_kind = ?"
        )
        with self._lock:
            return self._conn.execute(
                sql, (*rowid_rank.keys(), subject_kind)
            ).fetchall()

    def query(
        self,
        freetext_concat: str,
        subject_kind: str,
        top_k: int = 30,
    ) -> List[BM25Hit]:
        """执行 BM25 检索。

        - freetext_concat 为空时返回空列表
        - 户类硬隔离：仅返回 subject_kind 匹配的样本
        - label_source='auto' 的结果 bm25_score 乘 0.7
        """
        safe_query = self._build_fts_query(freetext_concat)
        if safe_query is None:
            return []

        rowid_rank = self._fetch_fts_rows(safe_query, top_k)
        if not rowid_rank:
            return []

        sample_rows = self._fetch_sample_meta(rowid_rank, subject_kind)
        return self._rank_hits(sample_rows, rowid_rank, top_k)

    def _rank_hits(
        self,
        sample_rows: list[tuple[int, str]],
        rowid_rank: dict[int, float],
        top_k: int,
    ) -> List[BM25Hit]:
        """对召回结果应用 auto 降权并按分数排序，截取 top_k。"""
        scored = []
        for sample_id, label_source in sample_rows:
            score = abs(float(rowid_rank[sample_id]))
            if label_source == "auto":
                score *= _AUTO_SCORE_FACTOR
            scored.append((score, sample_id, label_source or ""))
        scored.sort(key=lambda x: -x[0])
        return [
            BM25Hit(sample_id=sid, rank=i + 1, bm25_score=sc, label_source=ls)
            for i, (sc, sid, ls) in enumerate(scored[:top_k])
        ]

    def upsert_index(
        self, sample_id: int, freetext_concat: str, subject_kind: str
    ) -> None:
        """增量更新单条 FTS5 索引（INSERT，重复写入由 rebuild_index 清理）。

        FTS5 content 表模式下，直接 INSERT 新分词内容；
        同一 rowid 多次写入时 MATCH 查询仍只返回一条，语义正确。
        """
        tokenized = self.tokenize(freetext_concat)
        with self._lock:
            self._conn.execute(
                "INSERT INTO samples_fts(rowid, freetext_concat) VALUES (?, ?)",
                (sample_id, tokenized),
            )
            self._conn.commit()
        logger.debug("upsert_index sample_id=%d", sample_id)

    def rebuild_index(self, conn: sqlite3.Connection) -> None:
        """全量重建 FTS5 索引，原子热替换（线程锁切指针）。"""
        logger.info("开始全量重建 FTS5 索引")
        with conn:
            conn.execute("INSERT INTO samples_fts(samples_fts) VALUES('rebuild')")

        new_conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        with self._lock:
            old_conn = self._conn
            self._conn = new_conn
        old_conn.close()
        logger.info("FTS5 索引重建完成，连接已热替换")

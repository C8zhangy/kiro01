"""测试 BM25Retriever（3.1-bm25 验收）。"""
from __future__ import annotations

import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

# 确保 src 在路径中
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from retrieve.bm25_retriever import BM25Hit, BM25Retriever


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def db(tmp_path: Path) -> sqlite3.Connection:
    """创建数据库文件并建表，返回连接（用于插入测试数据）。"""
    db_file = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS import_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id TEXT NOT NULL UNIQUE,
            source_file TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            import_batch_id INTEGER NOT NULL,
            source_file TEXT NOT NULL DEFAULT '',
            row_index INTEGER NOT NULL DEFAULT 0,
            subject_kind TEXT NOT NULL,
            dedup_key TEXT NOT NULL UNIQUE,
            freetext_concat TEXT NOT NULL,
            label_source TEXT CHECK(label_source IN ('human','auto'))
        )
    """)
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS samples_fts USING fts5(
            freetext_concat,
            content='samples',
            content_rowid='id',
            tokenize='unicode61'
        )
    """)
    conn.commit()
    return conn


@pytest.fixture()
def retriever(db: sqlite3.Connection, tmp_path: Path) -> BM25Retriever:
    """BM25Retriever 使用自己的连接（check_same_thread=False），支持多线程。"""
    db_file = tmp_path / "test.db"
    return BM25Retriever(db_file)


def _insert_sample(
    conn: sqlite3.Connection,
    sample_id: int,
    freetext: str,
    subject_kind: str,
    label_source: str = "human",
) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO import_batches(id, batch_id, source_file) VALUES(1,'b1','f')"
    )
    conn.execute(
        """INSERT OR REPLACE INTO samples
           (id, import_batch_id, source_file, row_index, subject_kind, dedup_key, freetext_concat, label_source)
           VALUES (?, 1, 'f', ?, ?, ?, ?, ?)""",
        (sample_id, sample_id, subject_kind, f"key{sample_id}", freetext, label_source),
    )
    conn.commit()


# ---------------------------------------------------------------------------
# 验收测试
# ---------------------------------------------------------------------------

def test_instantiate_no_block(tmp_path: Path) -> None:
    """BM25Retriever 实例化不阻塞（jieba 后台加载）。"""
    db_file = tmp_path / "nb.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE samples(id INTEGER PRIMARY KEY, subject_kind TEXT, freetext_concat TEXT, label_source TEXT, dedup_key TEXT, import_batch_id INTEGER, source_file TEXT, row_index INTEGER, created_at TEXT)")
    conn.execute("CREATE VIRTUAL TABLE samples_fts USING fts5(freetext_concat, content='samples', content_rowid='id', tokenize='unicode61')")
    conn.commit()
    conn.close()

    start = time.monotonic()
    r = BM25Retriever(db_file)
    elapsed = time.monotonic() - start
    assert elapsed < 2.0, f"实例化耗时 {elapsed:.2f}s，疑似阻塞"
    r._conn.close()


def test_tokenize_chinese(tmp_path: Path) -> None:
    """tokenize 返回空格分隔的分词结果。"""
    db_file = tmp_path / "t.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE samples(id INTEGER PRIMARY KEY, subject_kind TEXT, freetext_concat TEXT, label_source TEXT, dedup_key TEXT, import_batch_id INTEGER, source_file TEXT, row_index INTEGER, created_at TEXT)")
    conn.execute("CREATE VIRTUAL TABLE samples_fts USING fts5(freetext_concat, content='samples', content_rowid='id', tokenize='unicode61')")
    conn.commit()
    conn.close()

    r = BM25Retriever(db_file)
    result = r.tokenize("中国银行转账")
    assert " " in result
    assert len(result.split()) >= 2
    r._conn.close()


def test_query_empty_string(retriever: BM25Retriever) -> None:
    """query('', ...) 返回空列表，无异常。"""
    assert retriever.query("", "personal") == []
    assert retriever.query("   ", "personal") == []


def test_query_after_upsert(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """写入 FTS5 后 query 能召回对应样本。"""
    _insert_sample(db, 1, "中国银行转账工资", "personal", "human")
    retriever.upsert_index(1, "中国银行转账工资", "personal")
    hits = retriever.query("中国银行转账", "personal")
    assert any(h.sample_id == 1 for h in hits)


def test_subject_kind_isolation_personal(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """personal 查询不返回 corporate 样本。"""
    _insert_sample(db, 2, "企业汇款对公转账", "corporate", "human")
    retriever.upsert_index(2, "企业汇款对公转账", "corporate")
    hits = retriever.query("企业汇款对公转账", "personal")
    assert all(h.sample_id != 2 for h in hits)


def test_subject_kind_isolation_corporate(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """corporate 查询不返回 personal 样本。"""
    _insert_sample(db, 3, "个人工资发放", "personal", "human")
    retriever.upsert_index(3, "个人工资发放", "personal")
    hits = retriever.query("个人工资发放", "corporate")
    assert all(h.sample_id != 3 for h in hits)


def test_auto_score_penalty(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """label_source='auto' 的 bm25_score 已乘 0.7。"""
    _insert_sample(db, 4, "自动标注样本测试", "personal", "auto")
    _insert_sample(db, 5, "自动标注样本测试", "personal", "human")
    retriever.upsert_index(4, "自动标注样本测试", "personal")
    retriever.upsert_index(5, "自动标注样本测试", "personal")

    hits = retriever.query("自动标注样本测试", "personal")
    auto_hits = [h for h in hits if h.sample_id == 4]
    human_hits = [h for h in hits if h.sample_id == 5]

    assert auto_hits, "auto 样本未召回"
    assert human_hits, "human 样本未召回"

    # auto 分数应约为 human 分数的 0.7 倍（同文本 BM25 分相同）
    ratio = auto_hits[0].bm25_score / human_hits[0].bm25_score
    assert abs(ratio - 0.7) < 1e-6, f"auto/human 分数比 {ratio} 不等于 0.7"


def test_manual_score_unaffected(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """label_source='human' 的分数不受影响（不乘系数）。"""
    _insert_sample(db, 6, "手动标注验证", "personal", "human")
    retriever.upsert_index(6, "手动标注验证", "personal")
    hits = retriever.query("手动标注验证", "personal")
    human_hits = [h for h in hits if h.sample_id == 6]
    assert human_hits
    # human 分数 > 0
    assert human_hits[0].bm25_score > 0


def test_upsert_updates_existing(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """upsert_index 能更新已有记录的 FTS5 内容。"""
    _insert_sample(db, 7, "原始内容", "personal", "human")
    retriever.upsert_index(7, "原始内容", "personal")

    # 更新 samples 表内容
    db.execute("UPDATE samples SET freetext_concat='更新后内容' WHERE id=7")
    db.commit()
    retriever.upsert_index(7, "更新后内容", "personal")

    hits_new = retriever.query("更新后内容", "personal")
    assert any(h.sample_id == 7 for h in hits_new)


def test_rebuild_index_no_block(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """rebuild_index 执行期间 query 不阻塞、不报错。"""
    _insert_sample(db, 8, "重建索引测试", "personal", "human")
    retriever.upsert_index(8, "重建索引测试", "personal")

    errors: list[Exception] = []

    def _query_loop() -> None:
        for _ in range(5):
            try:
                retriever.query("重建索引测试", "personal")
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
            time.sleep(0.01)

    t = threading.Thread(target=_query_loop)
    t.start()
    retriever.rebuild_index(db)
    t.join(timeout=5)
    assert not errors, f"并发查询出错：{errors}"


def test_concurrent_query_no_deadlock(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """并发调用 query 无死锁、无数据竞争。"""
    _insert_sample(db, 9, "并发测试数据", "personal", "human")
    retriever.upsert_index(9, "并发测试数据", "personal")

    errors: list[Exception] = []

    def _worker() -> None:
        try:
            retriever.query("并发测试数据", "personal")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=_worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)
    assert not errors, f"并发查询出错：{errors}"


def test_top_k_limit(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """top_k=30 时最多返回 30 条结果；库中不足时返回实际条数。"""
    for i in range(10, 45):
        _insert_sample(db, i, "批量测试数据相同文本", "personal", "human")
        retriever.upsert_index(i, "批量测试数据相同文本", "personal")

    hits = retriever.query("批量测试数据相同文本", "personal", top_k=30)
    assert len(hits) <= 30

    hits_small = retriever.query("批量测试数据相同文本", "personal", top_k=5)
    assert len(hits_small) <= 5


def test_special_chars_no_error(retriever: BM25Retriever, db: sqlite3.Connection) -> None:
    """FTS5 特殊字符不导致 SQL 注入或语法错误。"""
    _insert_sample(db, 50, "特殊字符测试", "personal", "human")
    retriever.upsert_index(50, "特殊字符测试", "personal")

    for special in ['中国"银行', "转账*", "工资'发放", "OR 1=1"]:
        try:
            retriever.query(special, "personal")
        except Exception as exc:  # noqa: BLE001
            pytest.fail(f"特殊字符 {special!r} 导致异常：{exc}")


def test_jieba_preload_wait(tmp_path: Path) -> None:
    """jieba 预加载完成前调用 query 能正常等待并返回结果。"""
    db_file = tmp_path / "wait.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE samples(id INTEGER PRIMARY KEY, subject_kind TEXT, freetext_concat TEXT, label_source TEXT, dedup_key TEXT, import_batch_id INTEGER, source_file TEXT, row_index INTEGER, created_at TEXT)")
    conn.execute("CREATE VIRTUAL TABLE samples_fts USING fts5(freetext_concat, content='samples', content_rowid='id', tokenize='unicode61')")
    conn.commit()

    r = BM25Retriever(db_file)
    r._conn = conn
    # 立即调用（jieba 可能还在加载）
    result = r.query("测试", "personal")
    assert isinstance(result, list)
    conn.close()

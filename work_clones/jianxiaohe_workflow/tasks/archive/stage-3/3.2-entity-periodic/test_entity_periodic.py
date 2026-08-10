"""测试 EntityRetriever 和 PeriodicRetriever。"""
from __future__ import annotations

import sqlite3
import pytest

from src.retrieve.entity_retriever import EntityRetriever
from src.retrieve.periodic_retriever import PeriodicRetriever


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def db_conn() -> sqlite3.Connection:
    """内存数据库，建表并插入基础数据。"""
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE import_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id TEXT NOT NULL UNIQUE,
            source_file TEXT NOT NULL,
            task_type TEXT,
            sample_count INTEGER DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO import_batches(batch_id, source_file) VALUES('b1','f.xlsx');

        CREATE TABLE samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            import_batch_id INTEGER NOT NULL,
            source_file TEXT NOT NULL,
            row_index INTEGER NOT NULL,
            display_name TEXT,
            legal_id TEXT,
            subject_kind TEXT NOT NULL,
            dedup_key TEXT NOT NULL UNIQUE,
            bank_name TEXT,
            account_no TEXT,
            bank_serial_no TEXT,
            timestamp_raw TEXT,
            income TEXT,
            expense TEXT,
            balance TEXT,
            counterparty_name TEXT,
            freetext_concat TEXT NOT NULL,
            org_mentions_json TEXT,
            person_mentions_json TEXT,
            net_amount REAL,
            balance_amount REAL,
            amount_bucket TEXT,
            counterparty_hash TEXT,
            label_type TEXT,
            label_info TEXT,
            label_source TEXT
        );

        CREATE TABLE entity_dict (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_type TEXT,
            entity_name TEXT NOT NULL,
            sample_id INTEGER NOT NULL
        );

        CREATE TABLE periodic_cache (
            account_no TEXT NOT NULL,
            counterparty_hash TEXT NOT NULL,
            last_ts TEXT NOT NULL,
            count_90d INTEGER NOT NULL DEFAULT 1,
            amount_cv_90d REAL,
            day_of_month_mode INTEGER,
            interval_days_median REAL,
            is_periodic INTEGER DEFAULT 0,
            PRIMARY KEY (account_no, counterparty_hash)
        );
    """)
    return conn


def _insert_sample(
    conn: sqlite3.Connection,
    *,
    sid: int,
    subject_kind: str = "personal",
    counterparty_hash: str = "hash_a",
    label_source: str = "human",
    account_no: str = "ACC001",
) -> None:
    conn.execute(
        "INSERT INTO samples(id,import_batch_id,source_file,row_index,subject_kind,"
        "dedup_key,freetext_concat,counterparty_hash,account_no,label_source)"
        " VALUES(?,1,'f.xlsx',?,?,?,?,?,?,?)",
        (sid, sid, subject_kind, f"dk{sid}", f"text{sid}", counterparty_hash, account_no, label_source),
    )
    conn.commit()


# ---------------------------------------------------------------------------
# EntityRetriever tests
# ---------------------------------------------------------------------------

class TestEntityRetriever:
    def test_empty_inputs_returns_empty(self, db_conn):
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        assert r.query("", [], "personal") == []

    def test_counterparty_hash_recalls_samples(self, db_conn):
        for i in (1, 2, 3):
            _insert_sample(db_conn, sid=i, counterparty_hash="hash_x")
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        hits = r.query("hash_x", [], "personal")
        assert len(hits) == 3
        assert all(h.match_type == "counterparty" for h in hits)

    def test_org_mention_recalls_via_entity_dict(self, db_conn):
        _insert_sample(db_conn, sid=10, counterparty_hash="hash_b")
        db_conn.execute(
            "INSERT INTO entity_dict(entity_type,entity_name,sample_id) VALUES('org','公司A',10)"
        )
        db_conn.commit()
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        hits = r.query("", ["公司A"], "personal")
        assert len(hits) == 1
        assert hits[0].sample_id == 10
        assert hits[0].match_type == "org_mention"

    def test_counterparty_score_higher_than_org_mention(self, db_conn):
        _insert_sample(db_conn, sid=20, counterparty_hash="hash_c")
        _insert_sample(db_conn, sid=21, counterparty_hash="hash_d")
        db_conn.execute(
            "INSERT INTO entity_dict(entity_type,entity_name,sample_id) VALUES('org','公司B',21)"
        )
        db_conn.commit()
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        hits = r.query("hash_c", ["公司B"], "personal")
        cp_hit = next(h for h in hits if h.match_type == "counterparty")
        org_hit = next(h for h in hits if h.match_type == "org_mention")
        assert cp_hit.score > org_hit.score

    def test_subject_kind_isolation(self, db_conn):
        _insert_sample(db_conn, sid=30, subject_kind="corporate", counterparty_hash="hash_e")
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        assert r.query("hash_e", [], "personal") == []

    def test_auto_score_multiplied(self, db_conn):
        _insert_sample(db_conn, sid=40, counterparty_hash="hash_f", label_source="auto")
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        hits = r.query("hash_f", [], "personal")
        assert len(hits) == 1
        assert abs(hits[0].score - 1.0 * 0.7) < 1e-9

    def test_dedup_keeps_higher_score(self, db_conn):
        """同 sample_id 被 counterparty 和 org_mention 两路命中，保留 counterparty 分。"""
        _insert_sample(db_conn, sid=50, counterparty_hash="hash_g")
        db_conn.execute(
            "INSERT INTO entity_dict(entity_type,entity_name,sample_id) VALUES('org','公司C',50)"
        )
        db_conn.commit()
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        hits = r.query("hash_g", ["公司C"], "personal")
        assert len(hits) == 1
        assert hits[0].match_type == "counterparty"
        assert hits[0].score == 1.0

    def test_top_k_limit(self, db_conn):
        for i in range(1, 41):
            _insert_sample(db_conn, sid=100 + i, counterparty_hash="hash_h")
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        hits = r.query("hash_h", [], "personal", top_k=30)
        assert len(hits) <= 30

    def test_no_samples_returns_empty(self, db_conn):
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        assert r.query("nonexistent_hash", [], "personal") == []

    def test_special_chars_no_exception(self, db_conn):
        r = EntityRetriever(db_path=":memory:", conn=db_conn)
        result = r.query("hash'; DROP TABLE samples;--", ["'; DROP TABLE--"], "personal")
        assert result == []


# ---------------------------------------------------------------------------
# PeriodicRetriever tests
# ---------------------------------------------------------------------------

class TestPeriodicRetriever:
    def test_empty_inputs_returns_empty(self, db_conn):
        r = PeriodicRetriever(db_path=":memory:", conn=db_conn)
        assert r.query("", "", "personal") == []

    def test_empty_account_no_returns_empty(self, db_conn):
        r = PeriodicRetriever(db_path=":memory:", conn=db_conn)
        assert r.query("", "hash_a", "personal") == []

    def test_empty_counterparty_hash_returns_empty(self, db_conn):
        r = PeriodicRetriever(db_path=":memory:", conn=db_conn)
        assert r.query("ACC001", "", "personal") == []

    def test_no_cache_returns_empty(self, db_conn):
        _insert_sample(db_conn, sid=1, counterparty_hash="hash_a")
        r = PeriodicRetriever(db_path=":memory:", conn=db_conn)
        assert r.query("ACC001", "hash_a", "personal") == []

    def test_cache_hit_recalls_samples(self, db_conn):
        _insert_sample(db_conn, sid=1, counterparty_hash="hash_a", account_no="ACC001")
        db_conn.execute(
            "INSERT INTO periodic_cache(account_no,counterparty_hash,last_ts,count_90d,"
            "interval_days_median) VALUES('ACC001','hash_a','2026-01-01',5,30.0)"
        )
        db_conn.commit()
        r = PeriodicRetriever(db_path=":memory:", conn=db_conn)
        hits = r.query("ACC001", "hash_a", "personal")
        assert len(hits) == 1
        assert hits[0].sample_id == 1

    def test_subject_kind_isolation(self, db_conn):
        _insert_sample(db_conn, sid=2, subject_kind="corporate", counterparty_hash="hash_b")
        db_conn.execute(
            "INSERT INTO periodic_cache(account_no,counterparty_hash,last_ts,count_90d)"
            " VALUES('ACC002','hash_b','2026-01-01',3)"
        )
        db_conn.commit()
        r = PeriodicRetriever(db_path=":memory:", conn=db_conn)
        assert r.query("ACC002", "hash_b", "personal") == []

    def test_auto_score_multiplied(self, db_conn):
        _insert_sample(db_conn, sid=3, counterparty_hash="hash_c", label_source="auto")
        db_conn.execute(
            "INSERT INTO periodic_cache(account_no,counterparty_hash,last_ts,count_90d)"
            " VALUES('ACC003','hash_c','2026-01-01',4)"
        )
        db_conn.commit()
        r = PeriodicRetriever(db_path=":memory:", conn=db_conn)
        hits = r.query("ACC003", "hash_c", "personal")
        assert len(hits) == 1
        assert abs(hits[0].score - 4.0 * 0.7) < 1e-9

    def test_top_k_limit(self, db_conn):
        for i in range(1, 41):
            _insert_sample(db_conn, sid=200 + i, counterparty_hash="hash_d")
        db_conn.execute(
            "INSERT INTO periodic_cache(account_no,counterparty_hash,last_ts,count_90d)"
            " VALUES('ACC004','hash_d','2026-01-01',10)"
        )
        db_conn.commit()
        r = PeriodicRetriever(db_path=":memory:", conn=db_conn)
        hits = r.query("ACC004", "hash_d", "personal", top_k=30)
        assert len(hits) <= 30

    def test_no_samples_returns_empty(self, db_conn):
        db_conn.execute(
            "INSERT INTO periodic_cache(account_no,counterparty_hash,last_ts,count_90d)"
            " VALUES('ACC005','hash_e','2026-01-01',2)"
        )
        db_conn.commit()
        r = PeriodicRetriever(db_path=":memory:", conn=db_conn)
        assert r.query("ACC005", "hash_e", "personal") == []

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path


_LOGGER = logging.getLogger(__name__)

BUSINESS_TABLES: tuple[str, ...] = (
    "import_batches",
    "samples",
    "entity_dict",
    "periodic_cache",
    "task_history",
    "decision_log",
    "sample_revision_log",
)
FTS_TABLE = "samples_fts"

SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS import_batches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id TEXT NOT NULL UNIQUE,
        source_file TEXT NOT NULL,
        task_type TEXT,
        sample_count INTEGER DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS samples (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        import_batch_id INTEGER NOT NULL REFERENCES import_batches(id),
        source_file TEXT NOT NULL,
        row_index INTEGER NOT NULL,
        display_name TEXT,
        legal_id TEXT,
        subject_kind TEXT NOT NULL CHECK(subject_kind IN ('personal','corporate')),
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
        label_source TEXT CHECK(label_source IN ('human','auto'))
    )
    """,
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS samples_fts USING fts5(
        freetext_concat,
        content='samples',
        content_rowid='id',
        tokenize='unicode61'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS entity_dict (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entity_type TEXT CHECK(entity_type IN ('person','org','location')),
        entity_name TEXT NOT NULL,
        sample_id INTEGER NOT NULL,
        FOREIGN KEY(sample_id) REFERENCES samples(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS periodic_cache (
        account_no TEXT NOT NULL,
        counterparty_hash TEXT NOT NULL,
        last_ts TEXT NOT NULL,
        count_90d INTEGER NOT NULL DEFAULT 1,
        amount_cv_90d REAL,
        day_of_month_mode INTEGER,
        interval_days_median REAL,
        is_periodic INTEGER DEFAULT 0,
        PRIMARY KEY (account_no, counterparty_hash)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS task_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        import_batch_id INTEGER REFERENCES import_batches(id),
        source_file TEXT NOT NULL,
        task_type TEXT CHECK(task_type IN ('classify','intake')),
        status TEXT CHECK(
            status IN ('SUCCESS','FAILED','PARTIAL','OCCUPIED','CANCELLED')
        ),
        start_time TEXT NOT NULL,
        end_time TEXT,
        total_rows INTEGER,
        dsl_hits INTEGER DEFAULT 0,
        l2_hits INTEGER DEFAULT 0,
        pending_rows INTEGER DEFAULT 0,
        error_message TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS decision_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_history_id INTEGER NOT NULL,
        row_index INTEGER NOT NULL,
        decision_level TEXT,
        label_type TEXT,
        label_info TEXT,
        confidence INTEGER,
        trace_summary TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(task_history_id) REFERENCES task_history(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sample_revision_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sample_id INTEGER NOT NULL,
        import_batch_id INTEGER,
        action TEXT NOT NULL,
        old_sample_json TEXT,
        old_label_type TEXT,
        old_label_info TEXT,
        old_label_source TEXT,
        new_label_type TEXT,
        new_label_info TEXT,
        new_label_source TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_samples_label_type ON samples(label_type)",
    "CREATE INDEX IF NOT EXISTS idx_samples_counterparty_hash ON samples(counterparty_hash)",
    "CREATE INDEX IF NOT EXISTS idx_entity_dict_sample_id ON entity_dict(sample_id)",
    "CREATE INDEX IF NOT EXISTS idx_entity_dict_name ON entity_dict(entity_name)",
)


class DatabaseCorruptionError(Exception):
    """integrity_check 失败时抛出，调用方应拒绝启动。"""


def init_database(db_path: Path) -> sqlite3.Connection:
    """打开/创建数据库，启用WAL，建表，执行integrity_check。"""
    database_path = Path(db_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path)
    try:
        _configure_connection(connection)
        _create_schema(connection)
        _assert_integrity(connection)
    except sqlite3.DatabaseError as exc:
        connection.close()
        raise DatabaseCorruptionError(f"数据库初始化失败：{database_path}: {exc}") from exc
    except Exception:
        connection.close()
        raise
    return connection


def _configure_connection(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    journal_mode = connection.execute("PRAGMA journal_mode = WAL").fetchone()
    if journal_mode is None or str(journal_mode[0]).lower() != "wal":
        raise RuntimeError("SQLite WAL 模式启用失败")


def _create_schema(connection: sqlite3.Connection) -> None:
    with connection:
        for statement in SCHEMA_STATEMENTS:
            connection.execute(statement)


def _assert_integrity(connection: sqlite3.Connection) -> None:
    rows = connection.execute("PRAGMA integrity_check").fetchall()
    messages = [str(row[0]) for row in rows]
    if messages != ["ok"]:
        joined = "; ".join(messages)
        _LOGGER.error("SQLite integrity_check 失败：%s", joined)
        raise DatabaseCorruptionError(f"SQLite integrity_check 失败：{joined}")

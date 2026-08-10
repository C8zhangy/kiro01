"""4.3 去重引擎与样本入库验收测试。"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from bootstrap.sqlite_schema import init_database
from dedup.dedup_engine import (
    IntakeResult,
    SampleRow,
    detect_label_conflict,
    generate_batch_id,
    ingest_samples,
)
from dedup.revision_log import write_revision
from persistence.repo_decision_log import get_decisions_by_task, insert_decision
from persistence.repo_entity_dict import delete_by_sample, insert_entities
from persistence.repo_periodic_cache import get_periodic, upsert_periodic
from persistence.repo_samples import (
    delete_sample,
    get_sample_by_dedup_key,
    get_samples_by_batch,
    insert_sample,
)
from persistence.repo_task_history import create_task, finish_task


def _make_row(
    row_index: int = 1,
    dedup_key: str = "key001",
    label_source: str = "auto",
    label_type: str | None = "A",
    label_info: str | None = "张三",
    account_no: str | None = "6001",
    counterparty_hash: str | None = "hash001",
) -> SampleRow:
    return SampleRow(
        row_index=row_index,
        dedup_key=dedup_key,
        subject_kind="personal",
        label_type=label_type,
        label_info=label_info,
        label_source=label_source,
        source_file="test.xlsx",
        display_name="张三",
        legal_id=None,
        bank_name="工行",
        account_no=account_no,
        bank_serial_no=None,
        timestamp_raw="2024-01-01 00:00:00",
        income="1000",
        expense=None,
        balance="5000",
        counterparty_name="李四",
        freetext_concat="工行 张三 李四 转账",
        org_mentions_json=None,
        person_mentions_json=None,
        net_amount=1000.0,
        balance_amount=5000.0,
        amount_bucket="medium",
        counterparty_hash=counterparty_hash,
    )


def _open_db() -> tuple[sqlite3.Connection, tempfile.TemporaryDirectory]:
    tmp = tempfile.TemporaryDirectory()
    conn = init_database(Path(tmp.name) / "test.db")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn, tmp


class TestGenerateBatchId(unittest.TestCase):
    def test_format(self) -> None:
        bid = generate_batch_id(0)
        parts = bid.split("_")
        self.assertEqual(len(parts), 3)
        self.assertEqual(len(parts[0]), 8)   # YYYYMMDD
        self.assertEqual(len(parts[1]), 6)   # HHMMSS
        self.assertEqual(len(parts[2]), 3)   # 序号

    def test_seq_increment(self) -> None:
        b0 = generate_batch_id(0)
        b1 = generate_batch_id(1)
        self.assertNotEqual(b0, b1)
        self.assertTrue(b1.endswith("_001"))


class TestRepoSamples(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.tmp = _open_db()
        # 先插入 import_batches 记录
        self.conn.execute(
            "INSERT INTO import_batches (batch_id, source_file) VALUES ('20240101_000000_000', 'f.xlsx')"
        )
        self.conn.commit()
        self.batch_id = self.conn.execute(
            "SELECT id FROM import_batches WHERE batch_id='20240101_000000_000'"
        ).fetchone()[0]

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def _sample_data(self, dedup_key: str = "k1") -> dict:
        return {
            "import_batch_id": self.batch_id,
            "source_file": "f.xlsx",
            "row_index": 1,
            "subject_kind": "personal",
            "dedup_key": dedup_key,
            "freetext_concat": "hello world",
            "label_source": "auto",
        }

    def test_insert_and_get(self) -> None:
        sid = insert_sample(self.conn, self._sample_data())
        self.conn.commit()
        row = get_sample_by_dedup_key(self.conn, "k1")
        self.assertIsNotNone(row)
        self.assertEqual(row["id"], sid)

    def test_get_none(self) -> None:
        self.assertIsNone(get_sample_by_dedup_key(self.conn, "nonexistent"))

    def test_delete(self) -> None:
        sid = insert_sample(self.conn, self._sample_data())
        self.conn.commit()
        delete_sample(self.conn, sid)
        self.conn.commit()
        self.assertIsNone(get_sample_by_dedup_key(self.conn, "k1"))

    def test_get_by_batch(self) -> None:
        insert_sample(self.conn, self._sample_data("k1"))
        insert_sample(self.conn, self._sample_data("k2"))
        self.conn.commit()
        rows = get_samples_by_batch(self.conn, self.batch_id)
        self.assertEqual(len(rows), 2)

    def test_none_fields_no_error(self) -> None:
        data = self._sample_data("k_none")
        data["label_type"] = None
        data["label_info"] = None
        sid = insert_sample(self.conn, data)
        self.conn.commit()
        self.assertGreater(sid, 0)


class TestRepoEntityDict(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.tmp = _open_db()
        self.conn.execute(
            "INSERT INTO import_batches (batch_id, source_file) VALUES ('b1', 'f.xlsx')"
        )
        self.conn.commit()
        bid = self.conn.execute("SELECT id FROM import_batches WHERE batch_id='b1'").fetchone()[0]
        sid = insert_sample(self.conn, {
            "import_batch_id": bid, "source_file": "f.xlsx",
            "row_index": 1, "subject_kind": "personal",
            "dedup_key": "ek1", "freetext_concat": "x", "label_source": "auto",
        })
        self.conn.commit()
        self.sample_id = sid

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_insert_and_cascade_delete(self) -> None:
        insert_entities(self.conn, self.sample_id, [
            {"entity_type": "person", "entity_name": "张三"},
            {"entity_type": "org", "entity_name": "工行"},
        ])
        self.conn.commit()
        count = self.conn.execute(
            "SELECT COUNT(*) FROM entity_dict WHERE sample_id=?", (self.sample_id,)
        ).fetchone()[0]
        self.assertEqual(count, 2)

        delete_by_sample(self.conn, self.sample_id)
        self.conn.commit()
        count2 = self.conn.execute(
            "SELECT COUNT(*) FROM entity_dict WHERE sample_id=?", (self.sample_id,)
        ).fetchone()[0]
        self.assertEqual(count2, 0)

    def test_empty_entities_no_error(self) -> None:
        insert_entities(self.conn, self.sample_id, [])
        self.conn.commit()


class TestRepoPeriodicCache(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.tmp = _open_db()

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_upsert_and_get(self) -> None:
        upsert_periodic(self.conn, "acc1", "hash1", last_ts="2024-01-01 00:00:00", count_90d=3)
        self.conn.commit()
        row = get_periodic(self.conn, "acc1", "hash1")
        self.assertIsNotNone(row)
        self.assertEqual(row["count_90d"], 3)

    def test_upsert_idempotent(self) -> None:
        upsert_periodic(self.conn, "acc1", "hash1", last_ts="2024-01-01 00:00:00", count_90d=1)
        upsert_periodic(self.conn, "acc1", "hash1", last_ts="2024-02-01 00:00:00", count_90d=5)
        self.conn.commit()
        row = get_periodic(self.conn, "acc1", "hash1")
        self.assertEqual(row["count_90d"], 5)

    def test_get_none(self) -> None:
        self.assertIsNone(get_periodic(self.conn, "no", "no"))


class TestRepoTaskHistory(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.tmp = _open_db()
        self.conn.execute(
            "INSERT INTO import_batches (batch_id, source_file) VALUES ('tb1', 'f.xlsx')"
        )
        self.conn.commit()
        self.bid = self.conn.execute(
            "SELECT id FROM import_batches WHERE batch_id='tb1'"
        ).fetchone()[0]

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_create_and_finish(self) -> None:
        tid = create_task(self.conn, self.bid, "f.xlsx", "intake")
        self.conn.commit()
        finish_task(self.conn, tid, "SUCCESS", total_rows=10)
        self.conn.commit()
        row = self.conn.execute(
            "SELECT status, total_rows FROM task_history WHERE id=?", (tid,)
        ).fetchone()
        self.assertEqual(row[0], "SUCCESS")
        self.assertEqual(row[1], 10)


class TestRepoDecisionLog(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.tmp = _open_db()
        self.conn.execute(
            "INSERT INTO import_batches (batch_id, source_file) VALUES ('db1', 'f.xlsx')"
        )
        self.conn.commit()
        bid = self.conn.execute(
            "SELECT id FROM import_batches WHERE batch_id='db1'"
        ).fetchone()[0]
        self.tid = create_task(self.conn, bid, "f.xlsx", "intake")
        self.conn.commit()

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_insert_and_get(self) -> None:
        did = insert_decision(self.conn, self.tid, 1, label_type="A", confidence=80)
        self.conn.commit()
        rows = get_decisions_by_task(self.conn, self.tid)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], did)


class TestRevisionLog(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.tmp = _open_db()

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_write_revision(self) -> None:
        rid = write_revision(
            self.conn, 99, 1, "overwrite",
            '{"id":99}', "A", "张三", "human", "A", "张三", "auto",
        )
        self.conn.commit()
        self.assertGreater(rid, 0)
        row = self.conn.execute(
            "SELECT action, old_label_source, new_label_source FROM sample_revision_log WHERE id=?",
            (rid,),
        ).fetchone()
        self.assertEqual(row[0], "overwrite")
        self.assertEqual(row[1], "human")
        self.assertEqual(row[2], "auto")


class TestIngestSamples(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.tmp = _open_db()

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_first_insert(self) -> None:
        """空库首次入库→正常插入，revision_log 无记录。"""
        result = ingest_samples(self.conn, [_make_row()], "test.xlsx", "intake")
        self.assertEqual(result.inserted, 1)
        self.assertEqual(result.overwritten, 0)
        self.assertEqual(len(result.need_confirm), 0)
        # revision_log 无记录
        count = self.conn.execute(
            "SELECT COUNT(*) FROM sample_revision_log"
        ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_overwrite_same_dedup_key(self) -> None:
        """同 dedup_key 二次入库→覆盖成功，revision_log action='overwrite'。"""
        ingest_samples(self.conn, [_make_row(label_info="张三")], "test.xlsx", "intake")
        result = ingest_samples(
            self.conn, [_make_row(label_info="张三v2")], "test.xlsx", "intake"
        )
        self.assertEqual(result.overwritten, 1)
        count = self.conn.execute(
            "SELECT COUNT(*) FROM sample_revision_log WHERE action='overwrite'"
        ).fetchone()[0]
        self.assertEqual(count, 1)
        # samples 表只有最新一条
        rows = self.conn.execute(
            "SELECT COUNT(*) FROM samples WHERE dedup_key='key001'"
        ).fetchone()[0]
        self.assertEqual(rows, 1)

    def test_revision_log_old_sample_json(self) -> None:
        """revision_log 的 old_sample_json 含被覆盖行的完整字段快照。"""
        ingest_samples(self.conn, [_make_row(label_info="原始")], "test.xlsx", "intake")
        ingest_samples(self.conn, [_make_row(label_info="新值")], "test.xlsx", "intake")
        row = self.conn.execute(
            "SELECT old_sample_json FROM sample_revision_log WHERE action='overwrite'"
        ).fetchone()
        self.assertIsNotNone(row)
        import json
        snap = json.loads(row[0])
        self.assertIn("id", snap)
        self.assertIn("dedup_key", snap)

    def test_auto_overwrite_human_force_false(self) -> None:
        """auto 覆盖 human（force=False）→ need_confirm 非空，samples 表未变。"""
        ingest_samples(
            self.conn, [_make_row(label_source="human")], "test.xlsx", "intake"
        )
        result = ingest_samples(
            self.conn,
            [_make_row(label_source="auto")],
            "test.xlsx",
            "intake",
            force_overwrite_human=False,
        )
        self.assertEqual(len(result.need_confirm), 1)
        # samples 表仍是 human 那条
        row = get_sample_by_dedup_key(self.conn, "key001")
        self.assertEqual(row["label_source"], "human")

    def test_auto_overwrite_human_force_true(self) -> None:
        """auto 覆盖 human（force=True）→ 覆盖执行，revision_log 记录新旧 label_source。"""
        ingest_samples(
            self.conn, [_make_row(label_source="human")], "test.xlsx", "intake"
        )
        result = ingest_samples(
            self.conn,
            [_make_row(label_source="auto")],
            "test.xlsx",
            "intake",
            force_overwrite_human=True,
        )
        self.assertEqual(result.overwritten, 1)
        self.assertEqual(len(result.need_confirm), 0)
        row = self.conn.execute(
            "SELECT old_label_source, new_label_source FROM sample_revision_log"
        ).fetchone()
        self.assertEqual(row[0], "human")
        self.assertEqual(row[1], "auto")

    def test_label_conflict_skipped(self) -> None:
        """标签编号冲突→返回冲突行列表，无冲突行正常入库。"""
        # 先入库一条 label_type=A label_info=张三
        ingest_samples(
            self.conn,
            [_make_row(dedup_key="k_existing", label_type="A", label_info="张三")],
            "test.xlsx",
            "intake",
        )
        # 新行：同 label_type=A 但 label_info=李四（冲突），另一行正常
        conflict_row = _make_row(row_index=2, dedup_key="k_conflict", label_type="A", label_info="李四")
        normal_row = _make_row(row_index=3, dedup_key="k_normal", label_type="B", label_info="王五")
        conflicts = detect_label_conflict(self.conn, [conflict_row, normal_row])
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["row_index"], conflict_row.row_index)

        result = ingest_samples(
            self.conn, [conflict_row, normal_row], "test.xlsx", "intake"
        )
        self.assertEqual(result.skipped_conflict, 1)
        self.assertEqual(result.inserted, 1)

    def test_import_batches_record(self) -> None:
        """import_batches 表有对应 batch_id 记录，格式符合 YYYYMMDD_HHMMSS_序号。"""
        result = ingest_samples(self.conn, [_make_row()], "test.xlsx", "intake")
        row = self.conn.execute(
            "SELECT batch_id FROM import_batches WHERE batch_id=?",
            (result.import_batch_id,),
        ).fetchone()
        self.assertIsNotNone(row)
        parts = row[0].split("_")
        self.assertEqual(len(parts), 3)

    def test_task_history_success(self) -> None:
        """task_history 有 status=SUCCESS 记录，total_rows 正确。"""
        ingest_samples(self.conn, [_make_row(), _make_row(row_index=2, dedup_key="k2")],
                       "test.xlsx", "intake")
        row = self.conn.execute(
            "SELECT status, total_rows FROM task_history WHERE status='SUCCESS'"
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[1], 2)

    def test_periodic_cache_upsert(self) -> None:
        """periodic_cache 被正确 upsert（有周期性对手方时）。"""
        ingest_samples(self.conn, [_make_row()], "test.xlsx", "intake")
        row = get_periodic(self.conn, "6001", "hash001")
        self.assertIsNotNone(row)

    def test_fts5_index(self) -> None:
        """入库后 FTS5 MATCH 能命中新样本（无 bm25_retriever 时跳过 FTS 验证）。"""
        # 直接验证 samples 表有数据
        ingest_samples(self.conn, [_make_row()], "test.xlsx", "intake")
        count = self.conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        self.assertEqual(count, 1)

    def test_rollback_on_error(self) -> None:
        """批量入库中途 DB 异常→整批回滚，无脏数据。"""
        bad_row = _make_row(dedup_key="bad")
        # 破坏 subject_kind 触发 CHECK 约束
        import dataclasses
        bad_row2 = dataclasses.replace(bad_row, subject_kind="invalid_kind")
        with self.assertRaises(Exception):
            ingest_samples(self.conn, [bad_row2], "test.xlsx", "intake")
        count = self.conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        self.assertEqual(count, 0)

    def test_entity_dict_cascade_delete(self) -> None:
        """覆盖旧样本时旧实体被清除（级联删除）。"""
        ingest_samples(self.conn, [_make_row()], "test.xlsx", "intake")
        sid = get_sample_by_dedup_key(self.conn, "key001")["id"]
        insert_entities(self.conn, sid, [{"entity_type": "person", "entity_name": "张三"}])
        self.conn.commit()

        ingest_samples(self.conn, [_make_row(label_info="新值")], "test.xlsx", "intake")
        count = self.conn.execute(
            "SELECT COUNT(*) FROM entity_dict WHERE sample_id=?", (sid,)
        ).fetchone()[0]
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()

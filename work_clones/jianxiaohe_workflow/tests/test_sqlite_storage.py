from __future__ import annotations

import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from bootstrap.atomic_writer import AtomicWriter
from bootstrap.sqlite_schema import BUSINESS_TABLES, DatabaseCorruptionError, init_database
from bootstrap.storage_init import backup_database, cleanup_tmp_files, ensure_storage_dirs


class SqliteStorageTests(unittest.TestCase):
    """SQLite 初始化、存储目录和原子写入验收测试。"""

    def test_init_database_creates_tables_fts_and_wal(self) -> None:
        """空目录首次初始化会创建业务表、FTS5 虚表并启用 WAL。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "jianxiaohe.db"

            connection = init_database(db_path)
            try:
                names = _schema_names(connection)
                journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
                integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                connection.close()

            self.assertEqual(set(BUSINESS_TABLES), names.intersection(BUSINESS_TABLES))
            self.assertIn("samples_fts", names)
            self.assertEqual("wal", journal_mode.lower())
            self.assertEqual("ok", integrity)

    def test_corrupt_database_raises_database_corruption_error(self) -> None:
        """损坏文件头会拒绝启动并抛出 DatabaseCorruptionError。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "jianxiaohe.db"
            db_path.write_bytes(b"not a sqlite database")

            with self.assertRaises(DatabaseCorruptionError):
                init_database(db_path)

    def test_storage_dirs_are_created_idempotently(self) -> None:
        """运行时目录 00~04 首次创建，重复调用不报错。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            base_dir = Path(tmp_dir)

            ensure_storage_dirs(base_dir)
            ensure_storage_dirs(base_dir)

            self.assertTrue(base_dir.is_dir())
            for index in range(5):
                self.assertTrue((base_dir / f"{index:02d}").is_dir())

    def test_backup_database_writes_db_bak(self) -> None:
        """启动备份会生成 jianxiaohe.db.bak 且内容一致。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "jianxiaohe.db"
            db_path.write_bytes(b"sqlite-content")

            backup_path = backup_database(db_path)

            self.assertEqual(db_path.with_suffix(".db.bak"), backup_path)
            self.assertEqual(b"sqlite-content", backup_path.read_bytes())
            self.assertEqual([], list(Path(tmp_dir).glob("*.tmp")))

    def test_cleanup_tmp_files_deletes_and_logs_warning(self) -> None:
        """启动残留清理会删除 .tmp 文件、计数并输出 WARNING。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            base_dir = Path(tmp_dir)
            nested_dir = base_dir / "nested"
            nested_dir.mkdir()
            tmp_paths = [base_dir / "a.tmp", nested_dir / "b.tmp"]
            for tmp_path in tmp_paths:
                tmp_path.write_text("pending", encoding="utf-8")

            with self.assertLogs("bootstrap.storage_init", level="WARNING") as logs:
                count = cleanup_tmp_files(base_dir)

            self.assertEqual(2, count)
            self.assertTrue(all(not tmp_path.exists() for tmp_path in tmp_paths))
            self.assertEqual(2, len(logs.output))

    def test_atomic_writer_success_replaces_content(self) -> None:
        """正常写入后目标内容正确且 .tmp 不残留。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            target_path = Path(tmp_dir) / "target.bin"
            target_path.write_bytes(b"old")

            with AtomicWriter(target_path) as file_obj:
                file_obj.write(b"new")

            self.assertEqual(b"new", target_path.read_bytes())
            self.assertEqual([], list(Path(tmp_dir).glob("*.tmp")))

    def test_atomic_writer_exception_keeps_target_and_cleans_tmp(self) -> None:
        """写入中异常时 .tmp 被清理，目标文件保持不变。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            target_path = Path(tmp_dir) / "target.bin"
            target_path.write_bytes(b"old")

            with self.assertRaises(RuntimeError):
                with AtomicWriter(target_path) as file_obj:
                    file_obj.write(b"partial")
                    raise RuntimeError("boom")

            self.assertEqual(b"old", target_path.read_bytes())
            self.assertEqual([], list(Path(tmp_dir).glob("*.tmp")))

    def test_concurrent_atomic_writer_last_complete_write_wins(self) -> None:
        """并发写同一目标时不会损坏文件，后完成写入覆盖前者。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            target_path = Path(tmp_dir) / "target.bin"
            first_entered = threading.Event()
            release_first = threading.Event()

            def write_first() -> None:
                with AtomicWriter(target_path) as file_obj:
                    first_entered.set()
                    file_obj.write(b"first")
                    release_first.wait(timeout=2)

            def write_second() -> None:
                first_entered.wait(timeout=2)
                with AtomicWriter(target_path) as file_obj:
                    file_obj.write(b"second")

            with ThreadPoolExecutor(max_workers=2) as pool:
                first_future = pool.submit(write_first)
                second_future = pool.submit(write_second)
                self.assertTrue(first_entered.wait(timeout=2))
                release_first.set()
                first_future.result(timeout=2)
                second_future.result(timeout=2)

            self.assertEqual(b"second", target_path.read_bytes())
            self.assertEqual([], list(Path(tmp_dir).glob("*.tmp")))


def _schema_names(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
    ).fetchall()
    return {str(row[0]) for row in rows}


if __name__ == "__main__":
    unittest.main()

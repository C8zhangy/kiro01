import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.config import Config  # noqa: E402
from src.core.syncer import SyncResult, Syncer  # noqa: E402
from src.manager import SyncManager  # noqa: E402
from src.state import InProgressItem, SyncState  # noqa: E402


def wait_until(predicate, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if predicate():
                return
        except (FileNotFoundError, PermissionError):
            pass
        time.sleep(0.05)
    raise AssertionError("condition was not met before timeout")


def make_config(tmp_path: Path, mode: str = "auto") -> Config:
    config = Config(tmp_path / "app.toml")
    config.load()
    config.set("sync.mode", mode)
    config.set("sync.chunk_size", 1024)
    config.set("delete.strategy", "permanent")
    return config


def make_manager(tmp_path: Path, mode: str = "auto") -> tuple[SyncManager, SyncState]:
    state = SyncState(tmp_path / "state.json")
    state.load()
    manager = SyncManager(make_config(tmp_path, mode), state)
    manager.start()
    return manager, state


def add_started_pair(manager: SyncManager, state: SyncState, a: Path, b: Path) -> str:
    pair_id = manager.add_pair(a, b)
    wait_until(lambda: state.get_pair(pair_id).initial_sync_done)
    return pair_id


def test_basic_sync(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    manager, state = make_manager(tmp_path)
    try:
        add_started_pair(manager, state, a, b)
        (a / "hello.txt").write_text("hello", encoding="utf-8")
        wait_until(lambda: (b / "hello.txt").read_text(encoding="utf-8") == "hello")
    finally:
        manager.shutdown()


def test_delete_propagates(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    manager, state = make_manager(tmp_path)
    try:
        add_started_pair(manager, state, a, b)
        (a / "x.txt").write_text("x", encoding="utf-8")
        wait_until(lambda: (b / "x.txt").exists())
        (a / "x.txt").unlink()
        wait_until(lambda: not (b / "x.txt").exists())
    finally:
        manager.shutdown()


def test_rename_propagates(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    manager, state = make_manager(tmp_path)
    try:
        add_started_pair(manager, state, a, b)
        (a / "x.txt").write_text("x", encoding="utf-8")
        wait_until(lambda: (b / "x.txt").exists())
        os.rename(a / "x.txt", a / "y.txt")
        wait_until(lambda: (b / "y.txt").exists() and not (b / "x.txt").exists())
    finally:
        manager.shutdown()


def test_initial_union(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "a.txt").write_text("a", encoding="utf-8")
    (b / "b.txt").write_text("b", encoding="utf-8")
    manager, state = make_manager(tmp_path)
    try:
        pair_id = manager.add_pair(a, b)
        wait_until(lambda: state.get_pair(pair_id).initial_sync_done, timeout=5.0)
        assert (a / "b.txt").read_text(encoding="utf-8") == "b"
        assert (b / "a.txt").read_text(encoding="utf-8") == "a"
    finally:
        manager.shutdown()


def test_pair_id_stable_and_invalid(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    manager, state = make_manager(tmp_path)
    try:
        first = add_started_pair(manager, state, a, b)
        second = manager.add_pair(a, b)
        assert first == second
        with pytest.raises(ValueError):
            manager.add_pair(tmp_path / "missing", b)
    finally:
        manager.shutdown()


def test_pause_resume(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    manager, state = make_manager(tmp_path)
    try:
        add_started_pair(manager, state, a, b)
        manager.pause_all()
        (a / "paused.txt").write_text("quiet", encoding="utf-8")
        time.sleep(1.0)
        assert not (b / "paused.txt").exists()
        manager.resume_all()
        (a / "active.txt").write_text("loud", encoding="utf-8")
        wait_until(lambda: (b / "active.txt").exists())
    finally:
        manager.shutdown()


def test_shutdown_clean_and_saves_state(tmp_path: Path) -> None:
    manager, _ = make_manager(tmp_path)
    try:
        assert manager.is_running()
    finally:
        manager.shutdown(timeout=1.0)

    assert not manager.is_running()
    assert (tmp_path / "state.json").exists()


def test_recover_requeues(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    state = SyncState(tmp_path / "state.json")
    state.load()
    config = make_config(tmp_path)
    manager = SyncManager(config, state)
    pair_id = manager._pair_id(a.resolve(), b.resolve())
    state.update_pair(pair_id, folder_a=str(a.resolve()), folder_b=str(b.resolve()))
    state.add_in_progress(
        pair_id,
        InProgressItem(str(a / "x.txt"), str(b / "x.txt"), str(b / "x.txt.tmp"), 1, 1, ""),
    )

    manager.recover()

    assert manager._queue.qsize() == 1


def test_manual_mode(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    manager, _ = make_manager(tmp_path, mode="manual")
    try:
        pair_id = manager.add_pair(a, b)
        (a / "manual.txt").write_text("manual", encoding="utf-8")
        time.sleep(1.0)
        assert not (b / "manual.txt").exists()
        manager.trigger_manual_sync(pair_id)
        wait_until(lambda: (b / "manual.txt").exists())
        with pytest.raises(KeyError):
            manager.trigger_manual_sync("unknown")
    finally:
        manager.shutdown()


def test_conflict_timestamp_and_stats(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "same.txt").write_text("newer", encoding="utf-8")
    (b / "same.txt").write_text("old", encoding="utf-8")
    os.utime(b / "same.txt", (1000, 1000))
    os.utime(a / "same.txt", (2000, 2000))
    manager, state = make_manager(tmp_path)
    try:
        pair_id = manager.add_pair(a, b)
        wait_until(lambda: state.get_pair(pair_id).initial_sync_done)
        assert (b / "same.txt").read_text(encoding="utf-8") == "newer"
        assert manager.get_stats().success >= 1
        snapshot = manager.get_stats()
        snapshot.success = 0
        assert manager.get_stats().success >= 1
    finally:
        manager.shutdown()


def test_shutdown_preserves_in_progress(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def slow_copy(self, src, dst, stop_flag=None, resume=True):
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + self.TMP_SUFFIX)
        copied = 0
        with src.open("rb") as src_file, tmp.open("wb") as dst_file:
            while chunk := src_file.read(1024):
                dst_file.write(chunk)
                copied += len(chunk)
                time.sleep(0.05)
                if stop_flag is not None and stop_flag.is_set():
                    return SyncResult(False, copied, partial=True, offset=copied)
        os.replace(tmp, dst)
        return SyncResult(True, copied)

    monkeypatch.setattr(Syncer, "copy_file", slow_copy)
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    manager, state = make_manager(tmp_path)
    try:
        pair_id = add_started_pair(manager, state, a, b)
        (a / "big.bin").write_bytes(b"x" * 100_000)
        wait_until(lambda: bool(state.get_pair(pair_id).in_progress))
        manager.shutdown(timeout=1.0)
    finally:
        manager.shutdown(timeout=1.0)

    data = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    items = data["pairs"][pair_id]["in_progress"]
    assert items and items[0]["offset"] > 0

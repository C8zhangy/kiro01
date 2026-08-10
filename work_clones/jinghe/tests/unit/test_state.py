import json
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.state import (  # noqa: E402
    STATE_VERSION,
    FailedItem,
    InProgressItem,
    PairState,
    SyncState,
)


def in_progress(src: str = "a.txt", offset: int = 0) -> InProgressItem:
    return InProgressItem(
        src=src,
        dst=f"dst/{src}",
        tmp=f"dst/{src}.tmp",
        size=2048,
        offset=offset,
        started="2026-05-18 23:00:00",
    )


def test_constants_and_dataclass_fields() -> None:
    assert STATE_VERSION == 1
    assert tuple(InProgressItem.__dataclass_fields__) == (
        "src",
        "dst",
        "tmp",
        "size",
        "offset",
        "started",
    )
    assert tuple(FailedItem.__dataclass_fields__) == (
        "src",
        "dst",
        "error",
        "retry_count",
        "next_retry",
    )
    assert tuple(PairState.__dataclass_fields__) == (
        "folder_a",
        "folder_b",
        "initial_sync_done",
        "last_full_scan",
        "sync_mode",
        "in_progress",
        "pending_failed",
    )


def test_load_missing_file_initializes_empty(tmp_path: Path) -> None:
    state = SyncState(tmp_path / "state.json")

    state.load()

    assert state.get_pair("any") is None


def test_update_pair_save_and_load_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    state = SyncState(path)
    state.update_pair("p1", folder_a="A", folder_b="B")
    state.save()

    loaded = SyncState(path)
    loaded.load()

    pair = loaded.get_pair("p1")
    assert pair is not None
    assert pair.folder_a == "A"
    assert pair.folder_b == "B"


def test_update_pair_partial_existing_update(tmp_path: Path) -> None:
    state = SyncState(tmp_path / "state.json")
    state.update_pair("p1", folder_a="A", folder_b="B")

    state.update_pair("p1", initial_sync_done=True)

    pair = state.get_pair("p1")
    assert pair is not None
    assert pair.folder_a == "A"
    assert pair.folder_b == "B"
    assert pair.initial_sync_done


def test_update_pair_missing_required_fields_raises(tmp_path: Path) -> None:
    state = SyncState(tmp_path / "state.json")

    with pytest.raises(ValueError):
        state.update_pair("p1", folder_a="A")


def test_in_progress_update_offset_save_and_load(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    state = SyncState(path)
    state.update_pair("p1", folder_a="A", folder_b="B")
    state.add_in_progress("p1", in_progress("a.txt"))
    state.update_offset("p1", "a.txt", 1024)
    state.save()

    loaded = SyncState(path)
    loaded.load()

    pair = loaded.get_pair("p1")
    assert pair is not None
    assert pair.in_progress[0].offset == 1024


def test_remove_in_progress_save_and_load(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    state = SyncState(path)
    state.update_pair("p1", folder_a="A", folder_b="B")
    state.add_in_progress("p1", in_progress("a.txt"))
    state.remove_in_progress("p1", "a.txt")
    state.save()

    loaded = SyncState(path)
    loaded.load()

    pair = loaded.get_pair("p1")
    assert pair is not None
    assert pair.in_progress == []


def test_add_in_progress_missing_pair_raises(tmp_path: Path) -> None:
    state = SyncState(tmp_path / "state.json")

    with pytest.raises(KeyError):
        state.add_in_progress("missing", in_progress())


def test_corrupt_json_is_backed_up_and_reset(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_text("not valid json [[[", encoding="utf-8")
    state = SyncState(path)

    state.load()

    assert state.get_pair("any") is None
    assert not path.exists()
    assert list(tmp_path.glob("state.json.broken.*"))


def test_save_async_throttles_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(SyncState, "THROTTLE_SECONDS", 0.3)
    path = tmp_path / "state.json"
    state = SyncState(path)
    state.update_pair("p1", folder_a="A", folder_b="B")
    state.save()
    initial_text = path.read_text(encoding="utf-8")

    state.update_pair("p1", initial_sync_done=True)
    for _ in range(100):
        state.save_async()

    assert path.read_text(encoding="utf-8") == initial_text
    deadline = time.time() + 2.0
    while time.time() < deadline:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["pairs"]["p1"]["initial_sync_done"]:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("async save did not flush updated state")


def test_concurrent_add_in_progress_keeps_all_items(tmp_path: Path) -> None:
    state = SyncState(tmp_path / "state.json")
    state.update_pair("p1", folder_a="A", folder_b="B")

    def worker(worker_id: int) -> None:
        for index in range(10):
            state.add_in_progress("p1", in_progress(f"{worker_id}-{index}.txt"))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    pair = state.get_pair("p1")
    assert pair is not None
    assert len(pair.in_progress) == 100


def test_chinese_paths_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    state = SyncState(path)
    state.update_pair("p1", folder_a="D:/工作", folder_b="E:/备份")
    state.save()

    raw = path.read_text(encoding="utf-8")
    loaded = SyncState(path)
    loaded.load()

    pair = loaded.get_pair("p1")
    assert "D:/工作" in raw
    assert pair is not None
    assert pair.folder_a == "D:/工作"

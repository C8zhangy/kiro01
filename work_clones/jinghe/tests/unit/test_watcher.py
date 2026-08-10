import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.filter import ExcludeFilter  # noqa: E402
from src.core.watcher import FileEvent, FolderWatcher  # noqa: E402


def wait_for_event(
    events: list[FileEvent],
    event_type: str,
    name: str,
    timeout: float = 5.0,
) -> FileEvent:
    deadline = time.time() + timeout
    while time.time() < deadline:
        for event in list(events):
            if event.type == event_type and event.src_path.name == name:
                return event
        time.sleep(0.05)
    raise AssertionError(f"missing {event_type} event for {name}: {events!r}")


def start_watcher(
    root: Path,
    events: list[FileEvent],
    patterns: list[str] | None = None,
    source_id: str = "A",
) -> FolderWatcher:
    watcher = FolderWatcher(root, source_id, events.append, ExcludeFilter(patterns or []))
    watcher.start()
    time.sleep(0.2)
    return watcher


def test_file_event_shape() -> None:
    assert tuple(FileEvent.__dataclass_fields__) == (
        "type",
        "src_path",
        "dest_path",
        "is_directory",
        "timestamp",
        "source_id",
    )
    assert FileEvent.__dataclass_params__.frozen
    assert hasattr(FileEvent, "__slots__")


def test_created_event(tmp_path: Path) -> None:
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events, source_id="left")
    before = time.time()
    try:
        (tmp_path / "fresh.txt").write_text("hello")
        event = wait_for_event(events, "created", "fresh.txt")
    finally:
        watcher.stop()

    assert event.src_path.name == "fresh.txt"
    assert event.dest_path is None
    assert not event.is_directory
    assert event.source_id == "left"
    assert before <= event.timestamp <= time.time()


def test_modified_event(tmp_path: Path) -> None:
    target = tmp_path / "existing.txt"
    target.write_text("old")
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events)
    try:
        target.write_text("new")
        event = wait_for_event(events, "modified", "existing.txt")
    finally:
        watcher.stop()

    assert event.src_path.name == "existing.txt"


def test_deleted_event(tmp_path: Path) -> None:
    target = tmp_path / "gone.txt"
    target.write_text("bye")
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events)
    try:
        target.unlink()
        event = wait_for_event(events, "deleted", "gone.txt")
    finally:
        watcher.stop()

    assert event.src_path.name == "gone.txt"


def test_moved_event(tmp_path: Path) -> None:
    src = tmp_path / "old.txt"
    dest = tmp_path / "new.txt"
    src.write_text("move")
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events)
    try:
        os.rename(src, dest)
        event = wait_for_event(events, "moved", "old.txt")
    finally:
        watcher.stop()

    assert event.dest_path is not None
    assert event.dest_path.name == "new.txt"


def test_recursive_subdirectory_event(tmp_path: Path) -> None:
    subdir = tmp_path / "sub"
    subdir.mkdir()
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events)
    try:
        (subdir / "child.txt").write_text("nested")
        event = wait_for_event(events, "created", "child.txt")
    finally:
        watcher.stop()

    assert event.src_path.parent.name == "sub"


def test_exclude_filter_blocks_matching_events(tmp_path: Path) -> None:
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events, patterns=["*.tmp"])
    try:
        (tmp_path / "ignored.tmp").write_text("skip")
        (tmp_path / "visible.txt").write_text("keep")
        wait_for_event(events, "created", "visible.txt")
        time.sleep(0.5)
    finally:
        watcher.stop()

    assert not any(event.src_path.name == "ignored.tmp" for event in events)


def test_pause_and_resume(tmp_path: Path) -> None:
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events)
    try:
        watcher.pause()
        (tmp_path / "paused.txt").write_text("quiet")
        time.sleep(1.0)
        assert not any(event.src_path.name == "paused.txt" for event in events)

        watcher.resume()
        (tmp_path / "active.txt").write_text("loud")
        wait_for_event(events, "created", "active.txt")
    finally:
        watcher.stop()


def test_is_paused(tmp_path: Path) -> None:
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events)
    try:
        watcher.pause()
        assert watcher.is_paused()
        watcher.resume()
        assert not watcher.is_paused()
    finally:
        watcher.stop()


def test_repeated_start_raises(tmp_path: Path) -> None:
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events)
    try:
        with pytest.raises(RuntimeError):
            watcher.start()
    finally:
        watcher.stop()


def test_repeated_stop_is_noop_and_thread_exits(tmp_path: Path) -> None:
    events: list[FileEvent] = []
    watcher = start_watcher(tmp_path, events)
    observer = watcher._observer

    watcher.stop()
    watcher.stop()

    assert observer is not None
    assert not observer.is_alive()

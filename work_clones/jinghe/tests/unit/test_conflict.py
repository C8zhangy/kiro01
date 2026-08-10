import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.comparator import FileMetadata  # noqa: E402
from src.core.conflict import ConflictInfo, ConflictResolver, Resolution  # noqa: E402


def meta(rel_path: str = "x.txt", mtime: float = 1000.0) -> FileMetadata:
    return FileMetadata(rel_path, 10, mtime, False, False, 0)


def conflict(
    rel_path: str = "x.txt",
    mtime_a: float = 1000.0,
    mtime_b: float = 1000.0,
    reason: str = "both_modified",
) -> ConflictInfo:
    return ConflictInfo(
        rel_path=rel_path,
        file_a=Path("A") / rel_path,
        file_b=Path("B") / rel_path,
        meta_a=meta(rel_path, mtime_a),
        meta_b=meta(rel_path, mtime_b),
        reason=reason,
    )


def test_resolution_values() -> None:
    assert Resolution.KEEP_A.value == "keep_a"
    assert Resolution.KEEP_B.value == "keep_b"
    assert Resolution.KEEP_BOTH.value == "keep_both"
    assert Resolution.SKIP.value == "skip"


def test_invalid_strategy_raises() -> None:
    with pytest.raises(ValueError):
        ConflictResolver(strategy="bad")


def test_set_strategy_invalid_raises() -> None:
    resolver = ConflictResolver()

    with pytest.raises(ValueError):
        resolver.set_strategy("bad")


def test_timestamp_keeps_newer_a() -> None:
    resolver = ConflictResolver()

    assert resolver.resolve(conflict(mtime_a=1005.0, mtime_b=1000.0)) == Resolution.KEEP_A


def test_timestamp_keeps_newer_b() -> None:
    resolver = ConflictResolver()

    assert resolver.resolve(conflict(mtime_a=1000.0, mtime_b=1005.0)) == Resolution.KEEP_B


def test_timestamp_tie_without_callback_skips() -> None:
    resolver = ConflictResolver()

    assert resolver.resolve(conflict(mtime_a=1000.0, mtime_b=1001.9)) == Resolution.SKIP


def test_timestamp_tie_uses_callback_once() -> None:
    calls: list[ConflictInfo] = []

    def ask(info: ConflictInfo) -> Resolution:
        calls.append(info)
        return Resolution.KEEP_BOTH

    resolver = ConflictResolver(ask_callback=ask)
    item = conflict(mtime_a=1000.0, mtime_b=1001.0)

    assert resolver.resolve(item) == Resolution.KEEP_BOTH
    assert calls == [item]


def test_ask_strategy_uses_callback() -> None:
    def ask(info: ConflictInfo) -> Resolution:
        return Resolution.KEEP_A

    resolver = ConflictResolver(strategy="ask", ask_callback=ask)

    assert resolver.resolve(conflict(mtime_a=1000.0, mtime_b=2000.0)) == Resolution.KEEP_A


def test_ask_strategy_without_callback_skips() -> None:
    resolver = ConflictResolver(strategy="ask")

    assert resolver.resolve(conflict()) == Resolution.SKIP


def test_type_conflict_forces_callback() -> None:
    calls: list[ConflictInfo] = []

    def ask(info: ConflictInfo) -> Resolution:
        calls.append(info)
        return Resolution.KEEP_B

    resolver = ConflictResolver(strategy="timestamp", ask_callback=ask)
    item = conflict(mtime_a=2000.0, mtime_b=1000.0, reason="type_conflict")

    assert resolver.resolve(item) == Resolution.KEEP_B
    assert calls == [item]


def test_type_conflict_without_callback_skips() -> None:
    resolver = ConflictResolver(strategy="timestamp")

    assert resolver.resolve(conflict(reason="type_conflict")) == Resolution.SKIP


def test_set_strategy_affects_next_resolve() -> None:
    def ask(info: ConflictInfo) -> Resolution:
        return Resolution.KEEP_BOTH

    resolver = ConflictResolver(ask_callback=ask)
    resolver.set_strategy("ask")

    assert resolver.resolve(conflict(mtime_a=2000.0, mtime_b=1000.0)) == Resolution.KEEP_BOTH


def test_resolve_writes_sync_info_log(caplog: pytest.LogCaptureFixture) -> None:
    resolver = ConflictResolver()

    with caplog.at_level(logging.INFO, logger="sync"):
        resolver.resolve(conflict(rel_path="docs/a.txt", mtime_a=1005.0, mtime_b=1000.0))

    assert len(caplog.records) == 1
    assert caplog.records[0].name == "sync"
    assert "docs/a.txt" in caplog.records[0].message
    assert "1005.0" in caplog.records[0].message
    assert "1000.0" in caplog.records[0].message
    assert "keep_a" in caplog.records[0].message

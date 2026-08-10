"""tests/perf/test_mixed_ops.py — 批量混合操作与内存稳定性压力测试。

测试场景：
- S3: 批量混合操作（创建 100 + 删除 50 + 修改 30）
- S4: 长时间运行（60s）内存稳定性

手动运行：pytest tests/perf/ -m perf --timeout=600 -s
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import tracemalloc
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.perf.conftest import (  # noqa: E402
    count_files,
    generate_files,
    wait_until,
)

logger = logging.getLogger(__name__)


def _wait_initial_sync(mgr, pair_id: str, timeout: float = 120.0) -> bool:
    """等待首次同步完成。"""
    return wait_until(
        lambda: (
            (ps := mgr.state.get_pair(pair_id)) is not None
            and ps.initial_sync_done
        ),
        timeout=timeout,
        interval=1.0,
    )


# ---------------------------------------------------------------------------
# S3：批量混合操作
# ---------------------------------------------------------------------------

@pytest.mark.perf
class TestMixedOperations:
    def test_mixed_create_delete_modify(self, tmp_path: Path, make_manager) -> None:
        """S3: 创建 100 + 删除 50 + 修改 30，等待稳定后 A/B 一致。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        generate_files(folder_a, count=1_000, size=64)

        mgr = make_manager
        try:
            pair_id = mgr.add_pair(folder_a, folder_b)

            assert _wait_initial_sync(mgr, pair_id, timeout=120), \
                "S3: 基础文件首次同步超时"
            logger.info("S3: 基础 1000 文件同步完成，开始混合操作...")

            errors: list[Exception] = []

            def create_worker() -> None:
                try:
                    for i in range(100):
                        f = folder_a / f"new_{i:04d}.txt"
                        f.write_bytes(b"new content " + str(i).encode())
                        time.sleep(0.02)
                except Exception as e:
                    errors.append(e)

            def delete_worker() -> None:
                try:
                    for i in range(50):
                        f = folder_a / "sub_0000" / f"file_{i:06d}.bin"
                        if f.exists():
                            f.unlink()
                        time.sleep(0.02)
                except Exception as e:
                    errors.append(e)

            def modify_worker() -> None:
                try:
                    for i in range(30):
                        f = folder_a / "sub_0001" / f"file_{i + 100:06d}.bin"
                        if f.exists():
                            f.write_bytes(b"modified " + str(i).encode())
                        time.sleep(0.03)
                except Exception as e:
                    errors.append(e)

            threads = [
                threading.Thread(target=create_worker, daemon=True),
                threading.Thread(target=delete_worker, daemon=True),
                threading.Thread(target=modify_worker, daemon=True),
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=30)

            assert not errors, f"S3: 并发操作异常: {errors}"
            logger.info("S3: 混合操作完成，等待同步稳定...")

            # 等待 B 端稳定：连续 3 次（间隔 2s）文件数不变
            counts: list[int] = []

            def is_stable() -> bool:
                counts.append(count_files(folder_b))
                if len(counts) >= 3 and counts[-1] == counts[-2] == counts[-3]:
                    return True
                return False

            wait_until(is_stable, timeout=120, interval=2.0)

            a_count = count_files(folder_a)
            b_count = count_files(folder_b)
            logger.info("S3: 最终 A=%d，B=%d", a_count, b_count)

            assert abs(a_count - b_count) <= 5, (
                f"S3: A/B 差异过大 A={a_count}, B={b_count}"
            )
        finally:
            mgr.shutdown(timeout=15.0)


# ---------------------------------------------------------------------------
# S4：内存稳定性（60s）
# ---------------------------------------------------------------------------

@pytest.mark.perf
class TestMemoryStability:
    def test_memory_stable_60s(self, tmp_path: Path, make_manager) -> None:
        """S4: 持续小修改 60s，tracemalloc 峰值增长不超基线 50MB。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        generate_files(folder_a, count=200, size=64)

        mgr = make_manager
        try:
            pair_id = mgr.add_pair(folder_a, folder_b)

            assert _wait_initial_sync(mgr, pair_id, timeout=60), \
                "S4: 初始同步超时"

            # 开始内存追踪
            tracemalloc.start()
            baseline_snapshot = tracemalloc.take_snapshot()
            baseline_size = sum(s.size for s in baseline_snapshot.statistics("lineno"))
            logger.info("S4: 基线内存 %.1f MB", baseline_size / 1024 / 1024)

            # 持续 60s 小修改
            stop_flag = threading.Event()

            def writer() -> None:
                i = 0
                while not stop_flag.is_set():
                    f = folder_a / "sub_0000" / f"file_{i % 100:06d}.bin"
                    if f.exists():
                        f.write_bytes(b"mem test " + str(i).encode())
                    i += 1
                    time.sleep(0.1)

            t = threading.Thread(target=writer, daemon=True)
            t.start()
            time.sleep(60)
            stop_flag.set()
            t.join(timeout=5)

            # 检查内存增长
            peak_snapshot = tracemalloc.take_snapshot()
            peak_size = sum(s.size for s in peak_snapshot.statistics("lineno"))
            tracemalloc.stop()

            growth_mb = (peak_size - baseline_size) / 1024 / 1024
            logger.info("S4: 峰值内存增长 %.1f MB（限制 50MB）", growth_mb)

            assert growth_mb < 50, (
                f"S4: 内存增长 {growth_mb:.1f}MB 超过 50MB 限制"
            )
        finally:
            mgr.shutdown(timeout=15.0)

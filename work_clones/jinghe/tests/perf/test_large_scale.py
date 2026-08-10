"""tests/perf/test_large_scale.py — 大文件续传与多文件首次同步压力测试。

测试场景：
- S1: 100MB 文件续传（手动构造 tmp，验证 _prepare_resume）
- S2: 10000 小文件首次同步（CI 友好）

手动运行：pytest tests/perf/ -m perf --timeout=600 -s
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.syncer import Syncer  # noqa: E402
from tests.perf.conftest import count_files, generate_files, wait_until, write_file  # noqa: E402

logger = logging.getLogger(__name__)

_100MB = 100 * 1024 * 1024


# ---------------------------------------------------------------------------
# S1：100MB 文件续传
# ---------------------------------------------------------------------------

@pytest.mark.perf
class TestResumeTransfer:
    def test_resume_100mb_file(self, tmp_path: Path) -> None:
        """S1: 100MB 文件续传成功，目标完整。

        流程：完整复制 → 删除目标保留 tmp → copy_file(resume=True) → 验证完整。
        """
        src = tmp_path / "src" / "big.bin"
        dst = tmp_path / "dst" / "big.bin"

        logger.info("S1: 写入 100MB 源文件...")
        write_file(src, _100MB, fill=b"\xAB")

        syncer = Syncer(delete_strategy="permanent", chunk_size=4 * 1024 * 1024)

        # 第一次完整复制
        result1 = syncer.copy_file(src, dst, resume=False)
        assert result1.success, f"S1 初次复制失败: {result1.error}"
        assert dst.stat().st_size == _100MB

        # 手动构造半完成的 tmp，模拟续传场景
        tmp_file = dst.with_name(dst.name + ".镜合tmp")
        half = _100MB // 2
        dst.unlink()
        with open(src, "rb") as f_src, open(tmp_file, "wb") as f_tmp:
            f_tmp.write(f_src.read(half))

        logger.info("S1: 模拟续传（tmp=%d bytes），开始续传...", half)
        result2 = syncer.copy_file(src, dst, resume=True)
        assert result2.success, f"S1 续传失败: {result2.error}"

        # 验证目标完整
        assert dst.stat().st_size == _100MB, f"S1 目标大小 {dst.stat().st_size} != {_100MB}"
        with open(dst, "rb") as f:
            head = f.read(4)
            f.seek(-4, 2)
            tail = f.read(4)
        assert head == b"\xAB\xAB\xAB\xAB", "S1 文件头内容错误"
        assert tail == b"\xAB\xAB\xAB\xAB", "S1 文件尾内容错误"
        logger.info("S1: 续传验证通过")

    def test_resume_tmp_oversized_restarts(self, tmp_path: Path) -> None:
        """S1 边界：tmp 偏移 > src.size 时自动清理重来。"""
        src = tmp_path / "src" / "small.bin"
        dst = tmp_path / "dst" / "small.bin"
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_bytes(b"hello" * 100)  # 500 bytes

        tmp_file = dst.with_name(dst.name + ".镜合tmp")
        tmp_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file.write_bytes(b"x" * 600)  # 600 > 500，应触发清理重来

        syncer = Syncer(delete_strategy="permanent")
        result = syncer.copy_file(src, dst, resume=True)

        assert result.success, f"oversized tmp 重来失败: {result.error}"
        assert dst.read_bytes() == b"hello" * 100


# ---------------------------------------------------------------------------
# S2：10000 小文件首次同步
# ---------------------------------------------------------------------------

@pytest.mark.perf
class TestTenThousandFiles:
    def test_initial_sync_10k_files(self, tmp_path: Path, make_manager) -> None:
        """S2: 10000 个 64B 小文件首次同步完成，文件数正确。"""
        folder_a = tmp_path / "A"
        folder_b = tmp_path / "B"
        folder_a.mkdir()
        folder_b.mkdir()

        logger.info("S2: 生成 10000 个文件...")
        generate_files(folder_a, count=10_000, size=64)

        mgr = make_manager
        pair_id = mgr.add_pair(folder_a, folder_b)

        start = time.time()
        done = wait_until(
            lambda: (
                (ps := mgr.state.get_pair(pair_id)) is not None
                and ps.initial_sync_done
            ),
            timeout=300,
            interval=1.0,
        )
        elapsed = time.time() - start
        b_count = count_files(folder_b)
        logger.info("S2: 同步等待 %.1f 秒，done=%s，B端文件数=%d", elapsed, done, b_count)

        assert done, f"S2: 首次同步未完成，当前已同步 {b_count}/10000 个"
        assert b_count == 10_000, f"S2: B 端文件数 {b_count} != 10000"

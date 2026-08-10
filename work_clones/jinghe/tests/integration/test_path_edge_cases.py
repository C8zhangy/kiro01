"""tests/integration/test_path_edge_cases.py — 路径边界情况集成测试。

测试矩阵覆盖：
- 长路径（261/500/1000 字符）
- 中文路径
- emoji 文件名
- 特殊字符文件名（空格、#、&、%、()）
- 连续点（a..b.txt）
- Windows 保留名（CON/PRN/AUX）→ 不崩溃
- 长文件名（250 字符）
- 软链接
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from threading import Event

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.syncer import Syncer  # noqa: E402
from src.core.watcher import FileEvent  # noqa: E402
from src.utils.paths import to_long_path  # noqa: E402


# ---------------------------------------------------------------------------
# 辅助工具
# ---------------------------------------------------------------------------

def wait_until(predicate, timeout: float = 10.0, interval: float = 0.2) -> bool:
    """轮询等待 predicate 为 True。"""
    start = time.time()
    while time.time() - start < timeout:
        if predicate():
            return True
        time.sleep(interval)
    return False


def make_syncer() -> Syncer:
    return Syncer(delete_strategy="permanent", chunk_size=64 * 1024)


def _make_long_dir(tmp_path: Path, target_len: int) -> Path:
    """创建总路径长度接近 target_len 的深层目录。"""
    current = tmp_path
    segment = "深层目录"  # 4 个汉字
    while len(str(current / segment)) < target_len - 30:
        current = current / segment
    long_str = "\\\\?\\" + str(current.resolve())
    os.makedirs(long_str, exist_ok=True)
    return current


def _write_file(path: Path, content: bytes = b"hello world") -> None:
    """用长路径前缀写入文件。"""
    with open(to_long_path(path), "wb") as f:
        f.write(content)


def _read_file(path: Path) -> bytes:
    """用长路径前缀读取文件。"""
    with open(to_long_path(path), "rb") as f:
        return f.read()


# ---------------------------------------------------------------------------
# 长路径测试
# ---------------------------------------------------------------------------

class TestLongPaths:
    @pytest.mark.parametrize("target_len", [261, 500, 1000])
    def test_copy_file_long_path(self, tmp_path: Path, target_len: int) -> None:
        """长路径（261/500/1000 字符）：copy_file 成功。"""
        src_dir = _make_long_dir(tmp_path / "src", target_len)
        dst_dir = _make_long_dir(tmp_path / "dst", target_len)

        src = src_dir / "file.txt"
        dst = dst_dir / "file.txt"
        content = b"long path content"
        _write_file(src, content)

        syncer = make_syncer()
        result = syncer.copy_file(src, dst)

        assert result.success, f"长路径 {target_len} 复制失败: {result.error}"
        assert _read_file(dst) == content


# ---------------------------------------------------------------------------
# 中文路径
# ---------------------------------------------------------------------------

class TestChinesePaths:
    def test_copy_file_chinese_dir_and_name(self, tmp_path: Path) -> None:
        """中文目录 + 中文文件名：复制成功，内容正确。"""
        src = tmp_path / "源文件夹" / "测试文件.txt"
        dst = tmp_path / "目标文件夹" / "测试文件.txt"
        content = "你好，世界！".encode("utf-8")

        os.makedirs(to_long_path(src.parent), exist_ok=True)
        _write_file(src, content)

        syncer = make_syncer()
        result = syncer.copy_file(src, dst)

        assert result.success, f"中文路径复制失败: {result.error}"
        assert _read_file(dst) == content


# ---------------------------------------------------------------------------
# Emoji 文件名
# ---------------------------------------------------------------------------

class TestEmojiFilenames:
    def test_copy_file_emoji_name(self, tmp_path: Path) -> None:
        """emoji 文件名 😀.txt：复制成功，内容正确。"""
        src = tmp_path / "src" / "😀.txt"
        dst = tmp_path / "dst" / "😀.txt"
        content = b"emoji file content"

        os.makedirs(to_long_path(src.parent), exist_ok=True)
        _write_file(src, content)

        syncer = make_syncer()
        result = syncer.copy_file(src, dst)

        assert result.success, f"emoji 文件名复制失败: {result.error}"
        assert _read_file(dst) == content


# ---------------------------------------------------------------------------
# 特殊字符文件名
# ---------------------------------------------------------------------------

class TestSpecialCharFilenames:
    @pytest.mark.parametrize("filename,content", [
        ("file #1 (copy).txt", b"space hash paren"),
        ("a&b%c.txt", b"ampersand percent"),
        ("a..b.txt", b"double dot"),
    ])
    def test_copy_file_special_chars(
        self, tmp_path: Path, filename: str, content: bytes
    ) -> None:
        """特殊字符文件名：复制成功，内容正确。"""
        src = tmp_path / "src" / filename
        dst = tmp_path / "dst" / filename

        os.makedirs(to_long_path(src.parent), exist_ok=True)
        _write_file(src, content)

        syncer = make_syncer()
        result = syncer.copy_file(src, dst)

        assert result.success, f"特殊字符 {filename!r} 复制失败: {result.error}"
        assert _read_file(dst) == content


# ---------------------------------------------------------------------------
# 长文件名（250 字符）
# ---------------------------------------------------------------------------

class TestLongFilename:
    def test_copy_file_250_char_filename(self, tmp_path: Path) -> None:
        """250 字符文件名：复制成功。

        注意：Syncer 内部会创建 filename + ".镜合tmp" 的临时文件，
        因此文件名本身最多 249 字符（249 + 5 = 254 ≤ 255 NTFS 限制）。
        """
        # 249 字符文件名（含扩展名），加 .镜合tmp 后缀共 254 字符，在 NTFS 255 限制内
        filename = "a" * 245 + ".txt"  # 249 字符
        src = tmp_path / "src" / filename
        dst = tmp_path / "dst" / filename
        content = b"long filename content"

        os.makedirs(to_long_path(src.parent), exist_ok=True)
        _write_file(src, content)

        syncer = make_syncer()
        result = syncer.copy_file(src, dst)

        assert result.success, f"长文件名复制失败: {result.error}"
        assert _read_file(dst) == content


# ---------------------------------------------------------------------------
# Windows 保留名（不崩溃）
# ---------------------------------------------------------------------------

class TestReservedNames:
    @pytest.mark.parametrize("reserved_name", ["CON.txt", "PRN.txt", "AUX.txt"])
    def test_reserved_name_event_not_crash(
        self, tmp_path: Path, reserved_name: str
    ) -> None:
        """Windows 保留名事件：不崩溃（mock FileEvent，验证不 raise）。"""
        # 不真正创建文件（Windows 不允许），只验证处理路径不崩溃
        fake_path = tmp_path / reserved_name
        event = FileEvent(
            type="modified",
            src_path=fake_path,
            dest_path=None,
            is_directory=False,
            timestamp=time.time(),
            source_id="test:A",
        )

        # 验证构造 FileEvent 不崩溃
        assert event.src_path.name == reserved_name

        # 验证 Syncer.copy_file 对不存在的保留名文件返回失败而非崩溃
        syncer = make_syncer()
        dst = tmp_path / "dst" / reserved_name
        result = syncer.copy_file(fake_path, dst)

        # 源文件不存在 → 返回失败结果，不抛异常
        assert not result.success
        assert result.error is not None


# ---------------------------------------------------------------------------
# 软链接
# ---------------------------------------------------------------------------

class TestSymlinks:
    def test_copy_symlink_creates_symlink(self, tmp_path: Path) -> None:
        """软链接：copy_symlink 产生 symlink（非普通文件）。"""
        target_file = tmp_path / "target.txt"
        _write_file(target_file, b"symlink target")

        src_link = tmp_path / "src" / "link.txt"
        dst_link = tmp_path / "dst" / "link.txt"

        os.makedirs(to_long_path(src_link.parent), exist_ok=True)

        try:
            os.symlink(str(target_file), to_long_path(src_link))
        except OSError as e:
            pytest.skip(f"无法创建符号链接（需开发者模式）: {e}")

        syncer = make_syncer()
        result = syncer.copy_symlink(src_link, dst_link)

        assert result.success, f"copy_symlink 失败: {result.error}"
        assert os.path.islink(to_long_path(dst_link)), "目标应为符号链接"
        # 归一化比较链接目标（Windows readlink 可能返回 \\?\ 前缀，需剥离后再 resolve）
        link_target = os.readlink(to_long_path(dst_link))
        if link_target.startswith("\\\\?\\"):
            link_target = link_target[4:]
        assert Path(link_target).resolve() == target_file.resolve(), (
            f"链接目标不匹配: {link_target} != {target_file}"
        )

    def test_copy_symlink_no_permission_skip(self, tmp_path: Path) -> None:
        """无权限创建 symlink → pytest.skip。"""
        src_link = tmp_path / "no_perm_link.txt"
        dst_link = tmp_path / "dst_link.txt"

        try:
            os.symlink(str(tmp_path / "nonexistent"), to_long_path(src_link))
        except OSError as e:
            pytest.skip(f"无法创建符号链接（需开发者模式）: {e}")

        # 如果能创建，验证 copy_symlink 不崩溃
        syncer = make_syncer()
        result = syncer.copy_symlink(src_link, dst_link)
        assert isinstance(result.success, bool)

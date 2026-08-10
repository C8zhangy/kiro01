"""USB 手动测试辅助脚本。

用法：
    python tests/manual/usb_test_helpers.py generate --target D:\\test_data --profile small
    python tests/manual/usb_test_helpers.py verify --a C:\\local --b D:\\usb
    python tests/manual/usb_test_helpers.py cleanup --path D:\\test_data
    python tests/manual/usb_test_helpers.py detect --path D:\\

直接 python 运行，不是 pytest。
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import shutil
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 文件系统检测
# ---------------------------------------------------------------------------

def detect_filesystem(path: Path) -> str:
    """返回路径所在分区的文件系统类型。

    Args:
        path: 任意路径（取其所在分区）。

    Returns:
        文件系统类型字符串，如 "NTFS"、"FAT32"、"exFAT"，或 "unknown"。
    """
    if sys.platform != "win32":
        return "unknown"
    import ctypes
    drive = path.resolve().drive + "\\"
    fs_buf = ctypes.create_unicode_buffer(256)
    result = ctypes.windll.kernel32.GetVolumeInformationW(
        drive, None, 0, None, None, None, fs_buf, 256
    )
    if result:
        return fs_buf.value
    return "unknown"


# ---------------------------------------------------------------------------
# 测试数据生成
# ---------------------------------------------------------------------------

def generate_test_data(target: Path, profile: str) -> None:
    """生成测试数据集。

    Args:
        target: 目标目录（不存在则创建）。
        profile: 数据规模：
            'small'  — 100 个 1MB 文件
            'mixed'  — 小(64B×200) + 中(10MB×5) + 大(100MB×1)
            'large'  — 1 个 5GB 文件（稀疏，FAT32 退化为真写）
    """
    target.mkdir(parents=True, exist_ok=True)
    fs = detect_filesystem(target)
    logger.info("目标目录：%s，文件系统：%s，profile：%s", target, fs, profile)

    if profile == "small":
        _gen_small(target)
    elif profile == "mixed":
        _gen_mixed(target)
    elif profile == "large":
        _gen_large(target, fs)
    else:
        raise ValueError(f"未知 profile：{profile}，可选：small / mixed / large")

    logger.info("数据生成完成：%s", target)


def _gen_small(target: Path) -> None:
    """生成 100 个 1MB 文件。"""
    sub = target / "small_files"
    sub.mkdir(exist_ok=True)
    for i in range(100):
        f = sub / f"file_{i:03d}.bin"
        f.write_bytes(b"S" * 1024 * 1024)
        if (i + 1) % 20 == 0:
            logger.info("  已生成 %d/100 个文件", i + 1)


def _gen_mixed(target: Path) -> None:
    """生成混合规模文件集。"""
    # 小文件：200 个 64B
    small_dir = target / "small"
    small_dir.mkdir(exist_ok=True)
    for i in range(200):
        (small_dir / f"s_{i:04d}.txt").write_bytes(b"x" * 64)

    # 中文件：5 个 10MB
    mid_dir = target / "medium"
    mid_dir.mkdir(exist_ok=True)
    for i in range(5):
        f = mid_dir / f"medium_{i}.bin"
        f.write_bytes(b"M" * 10 * 1024 * 1024)
        logger.info("  中文件 %d/5 生成完成", i + 1)

    # 大文件：1 个 100MB
    large_dir = target / "large"
    large_dir.mkdir(exist_ok=True)
    f = large_dir / "large_100mb.bin"
    f.write_bytes(b"L" * 100 * 1024 * 1024)
    logger.info("  大文件（100MB）生成完成")

    # 中文目录
    cn_dir = target / "中文目录"
    cn_dir.mkdir(exist_ok=True)
    (cn_dir / "测试文件.txt").write_text("中文内容测试", encoding="utf-8")


def _gen_large(target: Path, fs: str) -> None:
    """生成 5GB 文件（FAT32 退化为真写前 100MB）。"""
    size_5gb = 5 * 1024 * 1024 * 1024
    f = target / "large_5gb.bin"

    if fs.upper() == "FAT32":
        # FAT32 不支持稀疏文件，且单文件上限 4GB，生成 100MB 替代
        logger.warning("FAT32 不支持 5GB 文件（上限 4GB），改为生成 100MB 文件")
        f.write_bytes(b"F" * 100 * 1024 * 1024)
    else:
        # 稀疏文件：seek 到末尾写 1 字节
        with open(f, "wb") as fh:
            fh.seek(size_5gb - 1)
            fh.write(b"\x00")
        logger.info("  5GB 稀疏文件生成完成：%s", f)


# ---------------------------------------------------------------------------
# 一致性校验
# ---------------------------------------------------------------------------

def verify_consistency(
    a: Path,
    b: Path,
    ignore_patterns: list[str] | None = None,
) -> dict:
    """对比 A/B 两端文件一致性。

    Args:
        a: A 端根目录。
        b: B 端根目录。
        ignore_patterns: 忽略的文件名模式列表（简单字符串匹配）。

    Returns:
        dict 含：
            identical (int): 完全一致的文件数
            only_a (list[str]): 仅 A 端有的相对路径
            only_b (list[str]): 仅 B 端有的相对路径
            diff (list[str]): 两端都有但内容不同的相对路径
    """
    ignore_patterns = ignore_patterns or []
    result: dict = {"identical": 0, "only_a": [], "only_b": [], "diff": []}

    a_files = _scan_files(a, ignore_patterns)
    b_files = _scan_files(b, ignore_patterns)

    for rel in sorted(set(a_files) - set(b_files)):
        result["only_a"].append(rel)
    for rel in sorted(set(b_files) - set(a_files)):
        result["only_b"].append(rel)
    for rel in sorted(set(a_files) & set(b_files)):
        if _files_equal(a_files[rel], b_files[rel]):
            result["identical"] += 1
        else:
            result["diff"].append(rel)

    logger.info(
        "校验结果：identical=%d, only_a=%d, only_b=%d, diff=%d",
        result["identical"], len(result["only_a"]),
        len(result["only_b"]), len(result["diff"]),
    )
    return result


def _scan_files(root: Path, ignore_patterns: list[str]) -> dict[str, Path]:
    """递归扫描目录，返回 {相对路径: 绝对路径} 字典。"""
    files: dict[str, Path] = {}
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if any(pat in rel for pat in ignore_patterns):
            continue
        files[rel] = p
    return files


def _files_equal(p1: Path, p2: Path, sample_kb: int = 64) -> bool:
    """比较两个文件是否相同（大小 + mtime + 抽样哈希）。"""
    try:
        s1, s2 = p1.stat(), p2.stat()
    except OSError:
        return False
    if s1.st_size != s2.st_size:
        return False
    if abs(s1.st_mtime - s2.st_mtime) > 2.0:  # FAT32 容差 2s
        return False
    return _sample_hash(p1, sample_kb) == _sample_hash(p2, sample_kb)


def _sample_hash(path: Path, sample_kb: int = 64) -> str:
    """抽样哈希：读取开头 + 中间 + 末尾各 sample_kb KB。"""
    size = path.stat().st_size
    chunk = sample_kb * 1024
    h = hashlib.md5()
    try:
        with open(path, "rb") as f:
            h.update(f.read(chunk))
            if size > chunk * 2:
                f.seek(size // 2)
                h.update(f.read(chunk))
            if size > chunk:
                f.seek(max(0, size - chunk))
                h.update(f.read(chunk))
    except OSError:
        return ""
    return h.hexdigest()


# ---------------------------------------------------------------------------
# 清理
# ---------------------------------------------------------------------------

def cleanup(path: Path, force: bool = False) -> None:
    """清理测试目录（带二次确认和保护目录黑名单）。

    Args:
        path: 要清理的目录。
        force: True 时跳过确认直接删除（用于脚本化）。

    Raises:
        ValueError: 路径命中保护目录黑名单时。
    """
    path = path.resolve()
    _check_protected(path)

    if not path.exists():
        logger.warning("目录不存在，跳过清理：%s", path)
        return

    if not force:
        confirm = input(f"将删除 {path} 下所有内容，确认？(yes/no): ")
        if confirm.strip().lower() != "yes":
            logger.info("已取消清理")
            return

    shutil.rmtree(path, ignore_errors=True)
    logger.info("清理完成：%s", path)


def _check_protected(path: Path) -> None:
    """检查路径是否命中保护目录黑名单。"""
    forbidden = [
        Path("C:/").resolve(),
        Path.home().resolve(),
        Path("C:/Windows").resolve(),
        Path("C:/Program Files").resolve(),
        Path("C:/Program Files (x86)").resolve(),
    ]
    for protected in forbidden:
        if path == protected or path == protected.resolve():
            raise ValueError(f"拒绝清理保护目录：{path}")


if __name__ == "__main__":
    # 直接运行时转发到 CLI 模块
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from usb_test_cli import main  # noqa: E402
    main()

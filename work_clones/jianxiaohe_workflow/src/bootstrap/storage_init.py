from __future__ import annotations

import shutil
from pathlib import Path

from bootstrap.atomic_writer import AtomicWriter
from bootstrap.logging_center import get_logger


STORAGE_SUBDIRS: tuple[str, ...] = ("00", "01", "02", "03", "04")
LOGGER = get_logger("bootstrap.storage_init")


def ensure_storage_dirs(base_dir: Path) -> None:
    """确保 base_dir 及子目录 00~04 存在，不存在则创建。"""
    root_dir = Path(base_dir)
    root_dir.mkdir(parents=True, exist_ok=True)
    for subdir in STORAGE_SUBDIRS:
        (root_dir / subdir).mkdir(exist_ok=True)


def backup_database(db_path: Path) -> Path:
    """复制 db_path → db_path.with_suffix('.db.bak')，返回备份路径。"""
    source_path = Path(db_path)
    backup_path = source_path.with_suffix(".db.bak")
    with source_path.open("rb") as source_file:
        with AtomicWriter(backup_path) as backup_file:
            shutil.copyfileobj(source_file, backup_file)
    return backup_path


def cleanup_tmp_files(base_dir: Path) -> int:
    """扫描 base_dir 下所有 .tmp 文件并删除，每个记 WARNING。返回清理数量。"""
    root_dir = Path(base_dir)
    cleanup_count = 0
    if not root_dir.exists():
        return cleanup_count
    for tmp_path in sorted(root_dir.rglob("*.tmp")):
        if tmp_path.is_file():
            tmp_path.unlink()
            LOGGER.warning("清理启动残留临时文件：%s", tmp_path)
            cleanup_count += 1
    return cleanup_count

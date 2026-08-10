"""CLI smoke tests: python tests/integration/cli_smoke.py."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.config import Config  # noqa: E402
from src.logger import setup_logging  # noqa: E402
from src.manager import SyncManager  # noqa: E402
from src.state import SyncState  # noqa: E402

TOTAL_CASES = 14
LARGE_SIZE = 100 * 1024 * 1024
_folder_a: Path | None = None
_folder_b: Path | None = None
_work_dir: Path | None = None
_manager: SyncManager | None = None
_state: SyncState | None = None
_pair_id: str = ""
_case_index: int = 0

def setup_test_env() -> tuple[Path, Path, Path]:
    """创建临时 A、B 目录和 state 目录。"""
    work_dir = Path(tempfile.mkdtemp(prefix="jinghe_smoke_"))
    folder_a = work_dir / "A"
    folder_b = work_dir / "B"
    folder_a.mkdir()
    folder_b.mkdir()
    return folder_a, folder_b, work_dir

def teardown_test_env(work_dir: Path) -> None:
    """清理临时目录。"""
    shutil.rmtree(work_dir, ignore_errors=True)

def wait_until(
    predicate: Callable[[], bool],
    timeout: float = 10.0,
    interval: float = 0.3,
) -> bool:
    """轮询等待断言成立。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if predicate():
                return True
        except (FileNotFoundError, PermissionError, OSError):
            pass
        time.sleep(interval)
    return False

def run_case(name: str, func: Callable[[Path, Path], bool]) -> bool:
    """执行单个测试用例并打印结果。"""
    global _case_index
    _case_index += 1
    try:
        _wait_idle()
        _reset_folders()
        _wait_idle()
        ok = func(_require(_folder_a), _require(_folder_b))
        print(f"[{_case_index}/{TOTAL_CASES}] {name} ... {'PASS' if ok else 'FAIL'}")
        return ok
    except Exception:
        print(f"[{_case_index}/{TOTAL_CASES}] {name} ... FAIL")
        traceback.print_exc()
        return False


def case_create_file(a: Path, b: Path) -> bool:
    """A 新建文件后 B 同步出现。"""
    (a / "hello.txt").write_text("hello", encoding="utf-8")
    return wait_until(lambda: (b / "hello.txt").read_text(encoding="utf-8") == "hello")


def case_modify_file(a: Path, b: Path) -> bool:
    """A 修改文件后 B 内容更新。"""
    target = a / "modify.txt"
    target.write_text("old", encoding="utf-8")
    if not wait_until(lambda: (b / "modify.txt").exists()):
        return False
    target.write_text("new-content", encoding="utf-8")
    new_time = time.time() + 5.0
    os.utime(target, (new_time, new_time))
    return wait_until(lambda: (b / "modify.txt").read_text(encoding="utf-8") == "new-content")


def case_delete_file(a: Path, b: Path) -> bool:
    """A 删除文件后 B 同步删除。"""
    target = a / "delete.txt"
    target.write_text("bye", encoding="utf-8")
    if not wait_until(lambda: (b / "delete.txt").exists()):
        return False
    target.unlink()
    return wait_until(lambda: not (b / "delete.txt").exists())


def case_rename_file(a: Path, b: Path) -> bool:
    """A 重命名文件后 B 同步重命名。"""
    src = a / "x.txt"
    src.write_text("x", encoding="utf-8")
    if not wait_until(lambda: (b / "x.txt").exists()):
        return False
    os.rename(src, a / "y.txt")
    return wait_until(lambda: (b / "y.txt").exists() and not (b / "x.txt").exists())


def case_nested_dir(a: Path, b: Path) -> bool:
    """A 创建深层目录后 B 同步目录树。"""
    (a / "sub" / "deep").mkdir(parents=True)
    return wait_until(lambda: (b / "sub" / "deep").is_dir())


def case_file_in_nested(a: Path, b: Path) -> bool:
    """A 深层目录内新文件后 B 同步文件。"""
    nested = a / "sub" / "deep"
    nested.mkdir(parents=True)
    (nested / "a.txt").write_text("nested", encoding="utf-8")
    return wait_until(lambda: (b / "sub" / "deep" / "a.txt").exists())


def case_delete_nested_dir(a: Path, b: Path) -> bool:
    """A 删除目录树后 B 同步删除。"""
    nested = a / "sub" / "deep"
    nested.mkdir(parents=True)
    (nested / "a.txt").write_text("nested", encoding="utf-8")
    if not wait_until(lambda: (b / "sub" / "deep" / "a.txt").exists()):
        return False
    shutil.rmtree(a / "sub")
    return wait_until(lambda: not (b / "sub").exists())


def case_hidden_file(a: Path, b: Path) -> bool:
    """A 隐藏文件同步后 B 保留隐藏属性。"""
    _require(_manager).pause_all()
    target = a / "hidden.txt"
    target.write_text("hidden", encoding="utf-8")
    _set_hidden(target)
    _require(_manager).trigger_manual_sync(_pair_id)
    return wait_until(lambda: (b / "hidden.txt").exists() and _is_hidden(b / "hidden.txt"))


def case_large_file(a: Path, b: Path) -> bool:
    """A 同步 100MB 文件后 B 大小一致。"""
    _require(_manager).pause_all()
    _write_large_file(a / "large.bin", LARGE_SIZE)
    _require(_manager).trigger_manual_sync(_pair_id)
    return wait_until(lambda: (b / "large.bin").stat().st_size == LARGE_SIZE, 60.0)


def case_chinese_filename(a: Path, b: Path) -> bool:
    """A 中文文件名同步后 B 文件名一致。"""
    (a / "中文文件.txt").write_text("中文", encoding="utf-8")
    _require(_manager).trigger_manual_sync(_pair_id)
    return wait_until(lambda: (b / "中文文件.txt").read_text(encoding="utf-8") == "中文")


def case_long_path(a: Path, b: Path) -> bool:
    """A 超长路径文件同步后 B 同位置出现。"""
    rel = Path(*[f"long_dir_{i:02d}" for i in range(12)]) / "deep_file.txt"
    source = a / rel
    source.parent.mkdir(parents=True)
    source.write_text("long", encoding="utf-8")
    return wait_until(lambda: (b / rel).read_text(encoding="utf-8") == "long", 15.0)


def case_conflict_timestamp(a: Path, b: Path) -> bool:
    """双方冲突时按较新 mtime 胜出。"""
    _require(_manager).pause_all()
    (a / "same.txt").write_text("newer", encoding="utf-8")
    (b / "same.txt").write_text("old", encoding="utf-8")
    os.utime(b / "same.txt", (1000, 1000))
    os.utime(a / "same.txt", (2000, 2000))
    _require(_manager).trigger_manual_sync(_pair_id)
    return wait_until(lambda: (a / "same.txt").read_text(encoding="utf-8") == "newer" and (b / "same.txt").read_text(encoding="utf-8") == "newer")


def case_resume_after_interrupt(a: Path, b: Path) -> bool:
    """中断复制后重启 recover 继续完成。"""
    _write_large_file(a / "resume.bin", LARGE_SIZE)
    if not wait_until(lambda: bool(_require(_state).get_pair(_pair_id).in_progress), 15.0):
        return False
    _require(_manager).shutdown(timeout=0.1)
    if not any(b.glob("resume.bin.*tmp")):
        return False
    _restart_manager()
    _require(_manager).recover()
    return wait_until(lambda: (b / "resume.bin").stat().st_size == LARGE_SIZE, 60.0)


def case_excluded_pattern(a: Path, b: Path) -> bool:
    """默认排除模式下 tmp 文件不被同步。"""
    (a / "ignored.tmp").write_text("skip", encoding="utf-8")
    time.sleep(5.0)
    return not (b / "ignored.tmp").exists()


def main() -> int:
    """主入口。"""
    global _folder_a, _folder_b, _work_dir
    _folder_a, _folder_b, _work_dir = setup_test_env()
    setup_logging("INFO", _work_dir / "logs")
    try:
        _restart_manager()
        cases = [
            ("create", case_create_file), ("modify", case_modify_file),
            ("delete", case_delete_file), ("rename", case_rename_file),
            ("nested_dir", case_nested_dir), ("file_in_nested", case_file_in_nested),
            ("delete_nested_dir", case_delete_nested_dir), ("hidden", case_hidden_file),
            ("large", case_large_file), ("chinese", case_chinese_filename),
            ("long_path", case_long_path), ("conflict_timestamp", case_conflict_timestamp),
            ("resume_after_interrupt", case_resume_after_interrupt),
            ("excluded_pattern", case_excluded_pattern),
        ]
        passed = sum(1 for name, func in cases if run_case(name, func))
        failed = TOTAL_CASES - passed
        print(f"总计：{passed} 通过，{failed} 失败")
        return 0 if failed == 0 else 1
    finally:
        if _manager is not None:
            _manager.shutdown()
        teardown_test_env(_work_dir)
def _restart_manager() -> None:
    global _manager, _state, _pair_id
    if _manager is not None:
        _manager.shutdown()
    config = Config(_require(_work_dir) / "cfg.toml")
    config.load()
    config.set("sync.chunk_size", 1024)
    config.set("delete.strategy", "permanent")
    _state = SyncState(_require(_work_dir) / "state.json")
    _state.load()
    _manager = SyncManager(config, _state)
    _manager.start()
    _pair_id = _manager.add_pair(_require(_folder_a), _require(_folder_b))
    wait_until(lambda: _require(_state).get_pair(_pair_id).initial_sync_done, 15.0)
def _reset_folders() -> None:
    manager = _require(_manager)
    manager.pause_all()
    _clear_dir(_require(_folder_a))
    _clear_dir(_require(_folder_b))
    manager.resume_all()
    time.sleep(0.2)
def _wait_idle(timeout: float = 10.0) -> None:
    manager = _require(_manager)
    wait_until(lambda: manager._queue.empty() and all(f.done() for f in list(manager._futures)), timeout, 0.1)
def _clear_dir(path: Path) -> None:
    for child in path.iterdir():
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)
def _write_large_file(path: Path, size: int) -> None:
    chunk = b"x" * (1024 * 1024)
    with path.open("wb") as file:
        for _ in range(size // len(chunk)):
            file.write(chunk)
def _set_hidden(path: Path) -> None:
    if os.name != "nt":
        return
    import ctypes

    ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x02)
def _is_hidden(path: Path) -> bool:
    if os.name != "nt":
        return path.exists()
    import ctypes

    return bool(ctypes.windll.kernel32.GetFileAttributesW(str(path)) & 0x02)
def _require(value: object | None) -> object:
    if value is None:
        raise RuntimeError("smoke context is not initialized")
    return value
if __name__ == "__main__":
    sys.exit(main())

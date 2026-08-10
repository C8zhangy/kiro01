from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from collections import namedtuple
from ctypes import wintypes
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from bootstrap import file_lock_probe, mutex_guard
from bootstrap.file_lock_probe import (
    InsufficientDiskSpaceError,
    check_disk_space,
    is_file_locked,
)
from bootstrap.mutex_guard import MutexGuard, ensure_single_instance


GENERIC_READ_WRITE = 0xC0000000
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x00000080
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class MutexGuardTests(unittest.TestCase):
    """Windows 命名 Mutex 单例守卫验收测试。"""

    @unittest.skipUnless(sys.platform == "win32", "仅 Windows 支持命名 Mutex")
    def test_acquire_release_and_reacquire(self) -> None:
        """单进程获取成功，释放后可再次获取。"""
        name = _unique_mutex_name()
        with patch.object(mutex_guard, "MUTEX_NAME", name):
            first = MutexGuard()
            second = MutexGuard()
            self.assertTrue(first.acquire())
            try:
                self.assertFalse(second.acquire())
            finally:
                second.release()
                first.release()

            third = MutexGuard()
            self.assertTrue(third.acquire())
            third.release()

    @unittest.skipUnless(sys.platform == "win32", "仅 Windows 支持命名 Mutex")
    def test_context_manager_releases_mutex(self) -> None:
        """上下文退出后 Mutex 被释放。"""
        name = _unique_mutex_name()
        with patch.object(mutex_guard, "MUTEX_NAME", name):
            with MutexGuard() as guard:
                self.assertIsInstance(guard, MutexGuard)
                duplicate = MutexGuard()
                self.assertFalse(duplicate.acquire())

            reacquired = MutexGuard()
            self.assertTrue(reacquired.acquire())
            reacquired.release()

    @unittest.skipUnless(sys.platform == "win32", "仅 Windows 支持命名 Mutex")
    def test_second_process_detects_existing_mutex(self) -> None:
        """父进程持有 Mutex 时，子进程 acquire 返回 False。"""
        name = _unique_mutex_name()
        with patch.object(mutex_guard, "MUTEX_NAME", name):
            guard = MutexGuard()
            self.assertTrue(guard.acquire())
            try:
                result = _run_child_mutex_probe(name)
            finally:
                guard.release()

        self.assertEqual(0, result.returncode)

    @unittest.skipUnless(sys.platform == "win32", "仅 Windows 支持命名 Mutex")
    def test_ensure_single_instance_returns_guard(self) -> None:
        """首次入口调用成功返回 MutexGuard。"""
        name = _unique_mutex_name()
        with patch.object(mutex_guard, "MUTEX_NAME", name):
            guard = ensure_single_instance()
            try:
                self.assertIsInstance(guard, MutexGuard)
            finally:
                guard.release()

    def test_show_duplicate_warning_uses_chinese_text_and_exits(self) -> None:
        """重复启动弹窗文本为中文并以退出码 1 结束。"""
        with patch.object(mutex_guard, "_message_box", return_value=1) as message_box:
            with self.assertRaises(SystemExit) as raised:
                mutex_guard.show_duplicate_warning()

        self.assertEqual(1, raised.exception.code)
        args = message_box.call_args.args
        self.assertIn("程序已在运行", args[0])
        self.assertIn("监小盒", args[0])
        self.assertEqual("监小盒", args[1])


class FileLockProbeTests(unittest.TestCase):
    """文件占用检测和磁盘空间检查验收测试。"""

    @unittest.skipUnless(sys.platform == "win32", "仅 Windows 支持独占句柄检测")
    def test_is_file_locked_detects_locked_and_released_file(self) -> None:
        """临时文件被独占打开时返回 True，释放后返回 False。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            file_path = Path(tmp_dir) / "locked.xlsx"
            file_path.write_bytes(b"content")
            handle = _open_exclusive_handle(file_path)
            try:
                self.assertTrue(is_file_locked(file_path))
            finally:
                _close_handle(handle)

            self.assertFalse(is_file_locked(file_path))

    @unittest.skipUnless(sys.platform == "win32", "仅 Windows 支持独占句柄检测")
    def test_is_file_locked_returns_false_for_unlocked_file(self) -> None:
        """未占用文件返回 False。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            file_path = Path(tmp_dir) / "free.xlsx"
            file_path.write_bytes(b"content")

            self.assertFalse(is_file_locked(file_path))

    def test_is_file_locked_returns_false_for_missing_file(self) -> None:
        """不存在的路径返回 False。"""
        missing = Path(tempfile.gettempdir()) / f"{uuid.uuid4().hex}.xlsx"

        self.assertFalse(is_file_locked(missing))

    def test_check_disk_space_allows_enough_space_and_zero_required(self) -> None:
        """空间充足和 required_bytes=0 均不抛异常。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            target_dir = Path(tmp_dir)

            check_disk_space(target_dir, 0)
            check_disk_space(target_dir, 1)

    def test_check_disk_space_raises_with_fields_and_gb_message(self) -> None:
        """空间不足时抛出异常并携带 available/required 字节字段。"""
        usage = namedtuple("usage", "total used free")
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(
                file_lock_probe.shutil,
                "disk_usage",
                return_value=usage(total=100, used=90, free=10),
            ):
                with self.assertRaises(InsufficientDiskSpaceError) as raised:
                    check_disk_space(Path(tmp_dir), 11)

        self.assertEqual(10, raised.exception.available)
        self.assertEqual(11, raised.exception.required)
        self.assertIn("GB", str(raised.exception))

    def test_check_disk_space_missing_dir_raises_file_not_found(self) -> None:
        """目标目录不存在时抛 FileNotFoundError。"""
        missing = Path(tempfile.gettempdir()) / f"{uuid.uuid4().hex}-missing"

        with self.assertRaises(FileNotFoundError):
            check_disk_space(missing, 1)


def _unique_mutex_name() -> str:
    return f"Global\\JianXiaoHe_Test_{uuid.uuid4().hex}"


def _run_child_mutex_probe(name: str) -> subprocess.CompletedProcess[str]:
    code = (
        "import sys; "
        "from bootstrap import mutex_guard; "
        "mutex_guard.MUTEX_NAME = sys.argv[1]; "
        "guard = mutex_guard.MutexGuard(); "
        "sys.exit(0 if not guard.acquire() else 2)"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC_DIR)
    return subprocess.run(
        [sys.executable, "-c", code, name],
        cwd=PROJECT_ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=5,
        check=False,
    )


def _kernel32() -> object:
    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    dll.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    dll.CreateFileW.restype = wintypes.HANDLE
    dll.CloseHandle.argtypes = [wintypes.HANDLE]
    dll.CloseHandle.restype = wintypes.BOOL
    return dll


def _open_exclusive_handle(path: Path) -> int:
    ctypes.set_last_error(0)
    handle = _kernel32().CreateFileW(
        str(path),
        GENERIC_READ_WRITE,
        0,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    if handle == INVALID_HANDLE_VALUE:
        raise OSError(ctypes.get_last_error(), f"测试独占句柄打开失败：{path}")
    return handle


def _close_handle(handle: int) -> None:
    if not _kernel32().CloseHandle(handle):
        raise OSError(ctypes.get_last_error(), "测试句柄关闭失败")


if __name__ == "__main__":
    unittest.main()

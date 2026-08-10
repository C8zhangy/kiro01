"""tests/unit/test_system.py — system.py 单元测试。"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

from src.utils.system import (
    PROCESS_MODE_BACKGROUND_BEGIN,
    PROCESS_MODE_BACKGROUND_END,
    clear_slow_disk_cache,
    is_slow_disk,
    low_priority_context,
    restore_normal_priority,
    set_low_priority_io,
)


# ---------------------------------------------------------------------------
# 辅助：mock ctypes windll
# ---------------------------------------------------------------------------

def _make_kernel32_mock(set_result: int = 1) -> MagicMock:
    kernel32 = MagicMock()
    kernel32.GetCurrentProcess.return_value = 999
    kernel32.SetPriorityClass.return_value = set_result
    return kernel32


# ---------------------------------------------------------------------------
# set_low_priority_io
# ---------------------------------------------------------------------------

class TestSetLowPriorityIo:
    def test_calls_set_priority_class_with_begin_flag(self):
        kernel32 = _make_kernel32_mock()
        with patch("sys.platform", "win32"), \
             patch("ctypes.windll.kernel32", kernel32, create=True):
            result = set_low_priority_io()
        assert result is True
        kernel32.SetPriorityClass.assert_called_once_with(
            999, PROCESS_MODE_BACKGROUND_BEGIN
        )

    def test_returns_false_on_non_windows(self):
        with patch("sys.platform", "linux"):
            result = set_low_priority_io()
        assert result is False

    def test_returns_false_when_api_fails(self):
        kernel32 = _make_kernel32_mock(set_result=0)
        with patch("sys.platform", "win32"), \
             patch("ctypes.windll.kernel32", kernel32, create=True):
            result = set_low_priority_io()
        assert result is False

    def test_returns_false_on_exception(self):
        # ctypes 导入后抛异常
        with patch("sys.platform", "win32"), \
             patch("src.utils.system.set_low_priority_io", side_effect=Exception("fail")):
            # set_low_priority_io 内部 catch Exception，返回 False
            pass
        # 直接测 ctypes 调用失败路径：mock kernel32 抛异常
        kernel32 = MagicMock()
        kernel32.GetCurrentProcess.side_effect = OSError("no handle")
        with patch("sys.platform", "win32"), \
             patch("ctypes.windll.kernel32", kernel32, create=True):
            result = set_low_priority_io()
        assert result is False


# ---------------------------------------------------------------------------
# restore_normal_priority
# ---------------------------------------------------------------------------

class TestRestoreNormalPriority:
    def test_calls_set_priority_class_with_end_flag(self):
        kernel32 = _make_kernel32_mock()
        with patch("sys.platform", "win32"), \
             patch("ctypes.windll.kernel32", kernel32, create=True):
            result = restore_normal_priority()
        assert result is True
        kernel32.SetPriorityClass.assert_called_once_with(
            999, PROCESS_MODE_BACKGROUND_END
        )

    def test_returns_false_on_non_windows(self):
        with patch("sys.platform", "linux"):
            result = restore_normal_priority()
        assert result is False


# ---------------------------------------------------------------------------
# low_priority_context
# ---------------------------------------------------------------------------

class TestLowPriorityContext:
    def test_set_called_on_enter_restore_on_exit(self):
        with patch("src.utils.system.set_low_priority_io") as mock_set, \
             patch("src.utils.system.restore_normal_priority") as mock_restore:
            with low_priority_context():
                mock_set.assert_called_once()
                mock_restore.assert_not_called()
            mock_restore.assert_called_once()

    def test_restore_called_even_on_exception(self):
        with patch("src.utils.system.set_low_priority_io"), \
             patch("src.utils.system.restore_normal_priority") as mock_restore:
            with pytest.raises(ValueError):
                with low_priority_context():
                    raise ValueError("test error")
            mock_restore.assert_called_once()


# ---------------------------------------------------------------------------
# is_slow_disk
# ---------------------------------------------------------------------------

class TestIsSlowDisk:
    def setup_method(self):
        clear_slow_disk_cache()

    def test_slow_disk_when_fsync_exceeds_threshold(self, tmp_path):
        with patch("src.utils.system._measure_disk_speed", return_value=True):
            result = is_slow_disk(tmp_path)
        assert result is True

    def test_fast_disk_when_fsync_below_threshold(self, tmp_path):
        with patch("src.utils.system._measure_disk_speed", return_value=False):
            result = is_slow_disk(tmp_path)
        assert result is False

    def test_cache_reused_within_ttl(self, tmp_path):
        with patch("src.utils.system._measure_disk_speed", return_value=False) as mock_measure:
            is_slow_disk(tmp_path, cache_ttl=300)
            is_slow_disk(tmp_path, cache_ttl=300)
        # 第二次走缓存，_measure_disk_speed 只调用一次
        assert mock_measure.call_count == 1

    def test_cache_expired_remeasures(self, tmp_path):
        with patch("src.utils.system._measure_disk_speed", return_value=False) as mock_measure:
            is_slow_disk(tmp_path, cache_ttl=0)  # TTL=0 立即过期
            time.sleep(0.01)
            is_slow_disk(tmp_path, cache_ttl=0)
        assert mock_measure.call_count == 2

    def test_returns_false_on_exception(self, tmp_path):
        # _measure_disk_speed 抛异常时，is_slow_disk 应捕获并返回 False
        with patch("src.utils.system._measure_disk_speed", side_effect=OSError("disk error")):
            result = is_slow_disk(tmp_path)
        assert result is False

    def test_tmp_file_cleaned_up(self, tmp_path):
        """实际写测试：临时文件应被清理。"""
        import src.utils.system as sys_mod
        original = sys_mod._measure_disk_speed

        cleaned = []

        def patched(path):
            result = original(path)
            # 检查没有遗留 .tmp 文件
            leftover = list(tmp_path.glob(".镜合_disktest_*.tmp"))
            cleaned.append(len(leftover) == 0)
            return result

        with patch("src.utils.system._measure_disk_speed", side_effect=patched):
            is_slow_disk(tmp_path)

        assert all(cleaned)


# ---------------------------------------------------------------------------
# clear_slow_disk_cache
# ---------------------------------------------------------------------------

class TestClearSlowDiskCache:
    def setup_method(self):
        clear_slow_disk_cache()

    def test_clear_forces_remeasure(self, tmp_path):
        with patch("src.utils.system._measure_disk_speed", return_value=False) as mock_measure:
            is_slow_disk(tmp_path, cache_ttl=300)
            clear_slow_disk_cache()
            is_slow_disk(tmp_path, cache_ttl=300)
        assert mock_measure.call_count == 2


# ---------------------------------------------------------------------------
# _effective_workers（通过 ManagerRuntimeMixin）
# ---------------------------------------------------------------------------

class TestEffectiveWorkers:
    def _make_mixin(self, max_workers: int = 2):
        """创建最小化的 ManagerRuntimeMixin 实例。"""
        from src.manager_runtime import ManagerRuntimeMixin

        class FakeMixin(ManagerRuntimeMixin):
            def __init__(self):
                self.config = MagicMock()
                self.config.get.return_value = max_workers

        return FakeMixin()

    def test_slow_disk_returns_1(self, tmp_path):
        mixin = self._make_mixin(max_workers=4)
        with patch("src.utils.system._measure_disk_speed", return_value=True):
            clear_slow_disk_cache()
            result = mixin._effective_workers(tmp_path)
        assert result == 1

    def test_fast_disk_returns_max_workers(self, tmp_path):
        mixin = self._make_mixin(max_workers=4)
        with patch("src.utils.system._measure_disk_speed", return_value=False):
            clear_slow_disk_cache()
            result = mixin._effective_workers(tmp_path)
        assert result == 4


# ---------------------------------------------------------------------------
# 平台兼容性
# ---------------------------------------------------------------------------

class TestPlatformCompat:
    def test_set_low_priority_non_windows_no_exception(self):
        with patch("sys.platform", "darwin"):
            assert set_low_priority_io() is False

    def test_restore_non_windows_no_exception(self):
        with patch("sys.platform", "darwin"):
            assert restore_normal_priority() is False

    def test_low_priority_context_non_windows_no_exception(self):
        with patch("sys.platform", "darwin"):
            with low_priority_context():
                pass  # 不应抛异常

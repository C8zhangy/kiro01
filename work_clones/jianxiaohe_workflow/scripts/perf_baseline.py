from __future__ import annotations

import argparse
import ctypes
import logging
import queue
import sys
import threading
import time
import tracemalloc
from dataclasses import dataclass
from pathlib import Path
from typing import Any


LOGGER = logging.getLogger(__name__)
MAX_SECONDS = 8 * 60
MAX_MEMORY_MB = 4096.0
MAX_UI_RESPONSE_MS = 100.0
_SAMPLE_INTERVAL_SECONDS = 0.05
_KERNEL32: Any | None = None
_PSAPI: Any | None = None


@dataclass(frozen=True)
class PerfResult:
    """性能基线测试结果。"""

    total_rows: int
    elapsed_seconds: float
    peak_memory_mb: float
    ui_response_ms: float
    passed: bool


def run_perf_test(xlsx_path: str, expected_rows: int = 100_000) -> PerfResult:
    """执行性能基线测试，返回耗时/内存/响应指标。"""
    if expected_rows <= 0:
        raise ValueError("expected_rows 必须大于 0")
    path = Path(xlsx_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"性能测试文件不存在：{path}")

    _ensure_project_paths()
    sampler = _MemorySampler()
    start = time.perf_counter()
    sampler.start()
    try:
        total_rows = _count_xlsx_rows(path)
    finally:
        peak_memory_mb = sampler.stop()
    elapsed_seconds = time.perf_counter() - start
    ui_response_ms = _measure_ui_response_ms()
    passed = _is_passed(total_rows, expected_rows, elapsed_seconds, peak_memory_mb, ui_response_ms)
    result = PerfResult(total_rows, elapsed_seconds, peak_memory_mb, ui_response_ms, passed)
    _log_result(result, expected_rows)
    return result


def main(argv: list[str] | None = None) -> int:
    """命令行入口，执行一次性能基线测试。"""
    parser = argparse.ArgumentParser(description="监小盒性能基线测试")
    parser.add_argument("xlsx_path", help="10万行 .xlsx 测试文件路径")
    parser.add_argument("--expected-rows", type=int, default=100_000)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = run_perf_test(args.xlsx_path, args.expected_rows)
    return 0 if result.passed else 1


class _MemorySampler:
    def __init__(self) -> None:
        """初始化后台内存采样器，尚未启动线程。"""
        self._stop_event = threading.Event()
        self._peak_mb = 0.0
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        """启动 tracemalloc 与后台采样线程。"""
        tracemalloc.start()
        self._peak_mb = _read_memory_mb()
        self._thread.start()

    def stop(self) -> float:
        """停止采样，返回峰值内存（MB）。"""
        self._stop_event.set()
        self._thread.join(timeout=1.0)
        _, traced_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        traced_mb = traced_peak / 1024 / 1024
        return max(self._peak_mb, traced_mb)

    def _run(self) -> None:
        """后台线程：定期采样进程内存并更新峰值。"""
        while not self._stop_event.wait(_SAMPLE_INTERVAL_SECONDS):
            try:
                self._peak_mb = max(self._peak_mb, _read_memory_mb())
            except OSError:
                LOGGER.exception("内存采样失败")
                self._stop_event.set()


def _ensure_project_paths() -> None:
    """将项目根目录和 src/ 目录插入 sys.path，确保模块可导入。"""
    root = Path(__file__).resolve().parents[1]
    src_dir = root / "src"
    for path in (root, src_dir):
        path_text = str(path)
        if path_text not in sys.path:
            sys.path.insert(0, path_text)


def _count_xlsx_rows(path: Path) -> int:
    """使用 excel_reader 打开 xlsx 并统计所有工作表的非空行数。"""
    from io_layer.excel_reader import read_excel

    result = read_excel(path)
    try:
        return sum(_count_sheet_rows(sheet) for sheet in result.workbook.worksheets)
    finally:
        result.workbook.close()


def _count_sheet_rows(sheet: Any) -> int:
    """统计单个工作表中含有效值的行数。"""
    total = 0
    for row in sheet.iter_rows(values_only=True):
        if any(_cell_has_value(cell) for cell in row):
            total += 1
    return total


def _cell_has_value(value: object) -> bool:
    """判断单元格值是否为非空有效值。"""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def _read_memory_mb() -> float:
    """读取当前进程内存占用（MB），Windows 使用 WinAPI，其他平台用 tracemalloc。"""
    if sys.platform == "win32":
        return _read_windows_memory_mb()
    _, traced_peak = tracemalloc.get_traced_memory()
    return traced_peak / 1024 / 1024


def _read_windows_memory_mb() -> float:
    """通过 psapi.GetProcessMemoryInfo 读取 Windows 进程峰值工作集（MB）。"""
    counters = _ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    handle = _kernel32().GetCurrentProcess()
    ok = _psapi().GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    if not ok:
        raise OSError(ctypes.get_last_error(), "GetProcessMemoryInfo failed")
    peak = max(counters.PeakWorkingSetSize, counters.WorkingSetSize)
    return float(peak) / 1024 / 1024


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _kernel32() -> Any:
    """懒加载并缓存 kernel32.dll 句柄（含 GetCurrentProcess 签名）。"""
    global _KERNEL32
    if _KERNEL32 is None:
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        dll.GetCurrentProcess.argtypes = []
        dll.GetCurrentProcess.restype = ctypes.c_void_p
        _KERNEL32 = dll
    return _KERNEL32


def _psapi() -> Any:
    """懒加载并缓存 psapi.dll 句柄（含 GetProcessMemoryInfo 签名）。"""
    global _PSAPI
    if _PSAPI is None:
        dll = ctypes.WinDLL("psapi", use_last_error=True)
        dll.GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_ProcessMemoryCounters),
            ctypes.c_ulong,
        ]
        dll.GetProcessMemoryInfo.restype = ctypes.c_int
        _PSAPI = dll
    return _PSAPI


def _measure_ui_response_ms() -> float:
    """测量 UI 响应时间（ms）：优先用 tkinter Tcl，不可用时降级为队列估算。"""
    try:
        import tkinter as tk
    except ImportError:
        LOGGER.warning("tkinter 不可用，使用队列响应估算")
        return _measure_queue_response_ms()
    try:
        interp = tk.Tcl()
        return _measure_tcl_response_ms(interp)
    except tk.TclError as exc:
        LOGGER.warning("Tcl UI 响应测量失败：%s", exc)
        return _measure_queue_response_ms()


def _measure_tcl_response_ms(interp: Any) -> float:
    """用 Tcl after 0 回调测量 5 次事件循环响应，返回最大值（ms）。"""
    durations: list[float] = []
    for _ in range(5):
        interp.eval("set __perf_done 0")
        start = time.perf_counter()
        interp.eval("after 0 {set __perf_done 1}")
        while str(interp.getvar("__perf_done")) != "1":
            interp.eval("update")
        durations.append((time.perf_counter() - start) * 1000)
    return max(durations)


def _measure_queue_response_ms() -> float:
    """用 queue.Queue put/get 往返时间估算 UI 响应（ms）。"""
    q: queue.Queue[object] = queue.Queue(maxsize=1)
    start = time.perf_counter()
    q.put_nowait(object())
    q.get_nowait()
    return (time.perf_counter() - start) * 1000


def _is_passed(
    total_rows: int,
    expected_rows: int,
    elapsed_seconds: float,
    peak_memory_mb: float,
    ui_response_ms: float,
) -> bool:
    """判断所有性能指标是否全部达标。"""
    return (
        total_rows >= expected_rows
        and elapsed_seconds <= MAX_SECONDS
        and peak_memory_mb <= MAX_MEMORY_MB
        and ui_response_ms <= MAX_UI_RESPONSE_MS
    )


def _log_result(result: PerfResult, expected_rows: int) -> None:
    """将性能测试结果以 INFO 级别写入日志。"""
    LOGGER.info(
        "性能基线 rows=%d/%d elapsed=%.3fs peak=%.1fMB ui=%.2fms passed=%s",
        result.total_rows,
        expected_rows,
        result.elapsed_seconds,
        result.peak_memory_mb,
        result.ui_response_ms,
        result.passed,
    )


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import time
from pathlib import Path

try:
    from scripts.scan_network_imports import scan_all
except ModuleNotFoundError:
    from scan_network_imports import scan_all


LOGGER = logging.getLogger(__name__)
LAUNCH_WAIT_SECONDS = 5.0
MAX_EXE_SIZE_MB = 50.0


def verify_exe_launch(exe_path: str) -> bool:
    """验证 exe 可启动且不会立即异常退出。"""
    path = Path(exe_path).expanduser().resolve()
    if not path.exists():
        LOGGER.error("exe 不存在：%s", path)
        return False
    proc = subprocess.Popen([str(path)], cwd=str(path.parent))
    try:
        return _wait_for_launch_result(proc)
    finally:
        _stop_process(proc)


def verify_no_network(exe_path: str) -> bool:
    """验证源码扫描无外部网络库引用，exe_path 用于定位构建产物。"""
    path = Path(exe_path).expanduser().resolve()
    if not path.exists():
        LOGGER.error("exe 不存在：%s", path)
        return False
    root = Path(__file__).resolve().parents[1]
    findings = {}
    for scan_dir in (root / "src", root / "scripts"):
        findings.update(scan_all(scan_dir))
    if findings:
        _log_network_findings(findings)
        return False
    LOGGER.info("网络外联扫描通过：%s", path)
    return True


def verify_exe_size(exe_path: str, max_mb: float = MAX_EXE_SIZE_MB) -> bool:
    """验证单体 exe 体积不超过 max_mb。"""
    path = Path(exe_path).expanduser().resolve()
    if not path.exists():
        LOGGER.error("exe 不存在：%s", path)
        return False
    size_mb = path.stat().st_size / 1024 / 1024
    if size_mb > max_mb:
        LOGGER.error("exe 体积超限：%.2fMB > %.2fMB", size_mb, max_mb)
        return False
    LOGGER.info("exe 体积通过：%.2fMB <= %.2fMB", size_mb, max_mb)
    return True


def main(argv: list[str] | None = None) -> int:
    """命令行入口，执行打包后基础验证。"""
    parser = argparse.ArgumentParser(description="监小盒打包后验证")
    parser.add_argument("exe_path", help="dist/监小盒.exe 路径")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    checks = [
        verify_exe_size(args.exe_path),
        verify_no_network(args.exe_path),
        verify_exe_launch(args.exe_path),
    ]
    return 0 if all(checks) else 1


def _wait_for_launch_result(proc: subprocess.Popen[bytes]) -> bool:
    deadline = time.perf_counter() + LAUNCH_WAIT_SECONDS
    while time.perf_counter() < deadline:
        code = proc.poll()
        if code is None:
            time.sleep(0.1)
            continue
        if code != 0:
            LOGGER.error("exe 启动异常退出：code=%s", code)
            return False
        LOGGER.info("exe 启动后正常退出：code=0")
        return True
    LOGGER.info("exe 启动观察通过：pid=%s", proc.pid)
    return True


def _stop_process(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2.0)


def _log_network_findings(findings: dict[str, list[str]]) -> None:
    LOGGER.error("网络外联扫描失败：%d 个文件", len(findings))
    for filepath, messages in findings.items():
        LOGGER.error("  %s", filepath)
        for message in messages:
            LOGGER.error("    - %s", message)


if __name__ == "__main__":
    raise SystemExit(main())

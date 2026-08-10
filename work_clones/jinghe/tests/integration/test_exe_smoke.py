"""打包后 exe 冒烟验证。

使用方式：打包完成后手动运行
    python tests/integration/test_exe_smoke.py

或通过 pytest（需先完成打包）：
    pytest tests/integration/test_exe_smoke.py -v

验证：
- exe 文件存在且大小合理（≤ 25MB）
- 启动 exe → 等待 5 秒 → 检查进程存在 → kill
- exe 文件属性版本信息正确
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

# exe 路径（相对项目根）
EXE_PATH = Path(__file__).resolve().parents[2] / "dist" / "镜合.exe"
MAX_SIZE_BYTES = 25 * 1024 * 1024  # 25MB


def _exe_available() -> bool:
    """检查 exe 是否已打包。"""
    return EXE_PATH.exists()


# 所有测试在 exe 不存在时跳过
pytestmark = pytest.mark.skipif(
    not _exe_available(),
    reason=f"exe 未打包，跳过冒烟测试。请先运行 build_exe.bat。路径：{EXE_PATH}",
)


def test_exe_exists() -> None:
    """验证 exe 文件存在。"""
    assert EXE_PATH.exists(), f"exe 不存在：{EXE_PATH}"
    assert EXE_PATH.is_file(), f"路径不是文件：{EXE_PATH}"


def test_exe_size() -> None:
    """验证 exe 体积 ≤ 25MB。"""
    size = EXE_PATH.stat().st_size
    size_mb = size / 1024 / 1024
    assert size <= MAX_SIZE_BYTES, (
        f"exe 体积 {size_mb:.1f}MB 超过 25MB 限制，请检查 UPX 压缩是否生效"
    )


def test_exe_starts_and_shows_tray() -> None:
    """启动 exe 验证 5 秒内不崩溃。"""
    proc = subprocess.Popen(
        [str(EXE_PATH), "--silent"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(5)
        poll_result = proc.poll()
        assert poll_result is None, (
            f"进程在 5 秒内退出（退出码 {poll_result}），可能崩溃。"
            f"请检查 dist/镜合.exe 是否能正常启动。"
        )
    finally:
        _terminate_process_tree(proc)


def _terminate_process_tree(proc: subprocess.Popen[object]) -> None:
    """终止冒烟测试启动的进程树，避免 PyInstaller onefile 子进程残留。"""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_exe_version_info() -> None:
    """验证 exe 文件属性版本信息（仅 Windows）。"""
    if sys.platform != "win32":
        pytest.skip("版本信息检查仅支持 Windows")

    try:
        import win32api  # type: ignore[import]
    except ImportError:
        pytest.skip("需要 pywin32 才能读取版本信息")

    info = win32api.GetFileVersionInfo(str(EXE_PATH), "\\StringFileInfo\\080404b0\\ProductName")
    assert info == "镜合", f"ProductName 不匹配：{info!r}"

    version_info = win32api.GetFileVersionInfo(str(EXE_PATH), "\\")
    ms = version_info["FileVersionMS"]
    ls = version_info["FileVersionLS"]
    major = ms >> 16
    minor = ms & 0xFFFF
    assert major == 1 and minor == 0, f"版本号不匹配：{major}.{minor}"


# ---------------------------------------------------------------------------
# 直接运行时的简单报告
# ---------------------------------------------------------------------------

def _run_checks() -> None:
    """直接 python 运行时执行所有检查并打印结果。"""
    checks = [
        ("exe 存在", test_exe_exists),
        ("exe 体积 ≤ 25MB", test_exe_size),
        ("exe 启动不崩溃", test_exe_starts_and_shows_tray),
        ("exe 版本信息", test_exe_version_info),
    ]

    if not _exe_available():
        print(f"[跳过] exe 未打包，请先运行 build_exe.bat")
        print(f"       期望路径：{EXE_PATH}")
        return

    passed = 0
    failed = 0
    for name, fn in checks:
        try:
            fn()
            print(f"[通过] {name}")
            passed += 1
        except pytest.skip.Exception as e:
            print(f"[跳过] {name}：{e}")
        except Exception as e:
            print(f"[失败] {name}：{e}")
            failed += 1

    print(f"\n结果：{passed} 通过，{failed} 失败")


if __name__ == "__main__":
    _run_checks()

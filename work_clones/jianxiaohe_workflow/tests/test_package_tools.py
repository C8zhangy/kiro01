from __future__ import annotations

import ast
import sys
from pathlib import Path

from openpyxl import Workbook


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from scripts.perf_baseline import run_perf_test
from scripts.post_build_verify import verify_exe_size, verify_no_network
from bootstrap.resource_path import resource_path


def test_monitor_box_spec_declares_onefile_gui_bundle() -> None:
    """spec 文件声明 GUI 单体包、资源与排除项。"""
    spec_path = PROJECT_ROOT / "build" / "monitor_box.spec"
    source = spec_path.read_text(encoding="utf-8")

    ast.parse(source)

    assert "console=False" in source
    assert "name=\"监小盒\"" in source
    assert "collect_data_files(\"jieba\"" in source
    assert "collect_submodules(package_name)" in source
    assert "\"dedup\"" in source
    assert "\"io_layer\"" in source
    assert "\"persistence\"" in source
    assert "a.binaries" in source
    assert "a.datas" in source
    assert "COLLECT(" not in source
    assert "\"numpy\"" in source
    assert "\"matplotlib\"" in source


def test_perf_baseline_counts_rows_and_passes_small_fixture(tmp_path: Path) -> None:
    """性能脚本能读取 xlsx 并返回 PerfResult。"""
    xlsx_path = tmp_path / "张三_fixture.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    for idx in range(10):
        sheet.append([idx, f"交易{idx}", idx * 10])
    workbook.save(xlsx_path)

    result = run_perf_test(str(xlsx_path), expected_rows=10)

    assert result.total_rows == 10
    assert result.elapsed_seconds >= 0
    assert result.peak_memory_mb > 0
    assert result.ui_response_ms >= 0
    assert result.passed


def test_post_build_verify_network_and_size_checks(tmp_path: Path) -> None:
    """打包后验证脚本能执行体积检查与网络扫描。"""
    exe_path = tmp_path / "监小盒.exe"
    exe_path.write_bytes(b"MZ")

    assert verify_exe_size(str(exe_path), max_mb=1)
    assert verify_no_network(str(exe_path))


def test_resource_path_returns_path_object() -> None:
    """resource_path 在开发模式下返回项目根目录下的路径。"""
    result = resource_path("src/bootstrap/default_config.toml")
    assert isinstance(result, Path)
    assert result.exists(), f"resource_path 指向的文件不存在：{result}"

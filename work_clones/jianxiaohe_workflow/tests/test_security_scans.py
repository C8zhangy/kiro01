from __future__ import annotations

import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from scripts.scan_bare_print import scan_bare_print
from scripts.scan_hardcoded_terms import scan_hardcoded_terms
from scripts.scan_network_imports import scan_all, scan_file_for_network
from scripts.security_check import run_all_checks


def test_network_scan_detects_banned_import_patterns(tmp_path: Path) -> None:
    """网络扫描能检出 import/from/__import__ 禁用模式。"""
    source = tmp_path / "bad_network.py"
    source.write_text(
        "\n".join(
            [
                "import socket",
                "from requests import get",
                "from urllib.request import urlopen",
                "mod = __import__('requests')",
                "import http.client as http_client",
                "from ftplib import FTP",
            ]
        ),
        encoding="utf-8",
    )

    violations = scan_file_for_network(source)

    assert len(violations) >= 6
    assert any("socket" in item for item in violations)
    assert any("requests.get" in item for item in violations)
    assert any("urllib.request.urlopen" in item for item in violations)
    assert any("http.client" in item for item in violations)
    assert any("ftplib.FTP" in item for item in violations)


def test_network_scan_ignores_plain_strings(tmp_path: Path) -> None:
    """字符串中出现 socket 或 requests 不会被当作网络调用。"""
    source = tmp_path / "clean.py"
    source.write_text('TEXT = "socket requests urllib"\n', encoding="utf-8")

    assert scan_file_for_network(source) == []


def test_hardcoded_terms_scan_detects_source_literals(tmp_path: Path) -> None:
    """硬编码业务词扫描能检出源码字符串字面量中的分类词。"""
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "rules.py").write_text('label = "工资"\n', encoding="utf-8")

    findings = scan_hardcoded_terms(src_dir)

    assert str(src_dir / "rules.py") in findings
    assert "工资" in findings[str(src_dir / "rules.py")][0]


def test_hardcoded_terms_scan_excludes_tests_and_config(tmp_path: Path) -> None:
    """测试目录和 config/settings 文件中的同类词不作为源码硬编码误报。"""
    root = tmp_path / "project"
    tests_dir = root / "tests"
    tests_dir.mkdir(parents=True)
    (tests_dir / "test_terms.py").write_text('label = "工资"\n', encoding="utf-8")
    (root / "config.toml").write_text('keyword = "工资"\n', encoding="utf-8")
    (root / "settings.toml").write_text('keyword = "工资"\n', encoding="utf-8")

    assert scan_hardcoded_terms(root) == {}


def test_bare_print_scan_detects_print_only(tmp_path: Path) -> None:
    """裸 print 会被检出，logging 调用不会误报。"""
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "bad.py").write_text('print("debug")\n', encoding="utf-8")
    (src_dir / "good.py").write_text(
        "import logging\nlogger = logging.getLogger(__name__)\nlogger.info('ok')\n",
        encoding="utf-8",
    )

    findings = scan_bare_print(src_dir)

    assert str(src_dir / "bad.py") in findings
    assert str(src_dir / "good.py") not in findings


def test_security_check_returns_one_when_any_scan_fails(tmp_path: Path) -> None:
    """聚合入口中任一扫描失败时 exit code 为 1。"""
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "bad.py").write_text("import requests\n", encoding="utf-8")

    assert run_all_checks(src_dir) == 1


def test_security_check_returns_zero_for_clean_source(tmp_path: Path) -> None:
    """聚合入口在干净源码目录上返回 0。"""
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "clean.py").write_text(
        "import logging\nlogger = logging.getLogger(__name__)\nlogger.info('ok')\n",
        encoding="utf-8",
    )

    assert run_all_checks(src_dir) == 0


def test_current_src_has_no_bare_print() -> None:
    """当前 src 目录不应残留裸 print 调用。"""
    assert scan_bare_print(SRC_DIR) == {}

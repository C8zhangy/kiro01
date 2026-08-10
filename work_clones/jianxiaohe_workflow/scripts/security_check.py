from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

try:
    from scripts.scan_bare_print import scan_bare_print
    from scripts.scan_hardcoded_terms import scan_hardcoded_terms
    from scripts.scan_network_imports import scan_all
except ModuleNotFoundError:
    from scan_bare_print import scan_bare_print
    from scan_hardcoded_terms import scan_hardcoded_terms
    from scan_network_imports import scan_all


_LOGGER = logging.getLogger("security_check")


def run_all_checks(src_dir: Path) -> int:
    """执行全部安全扫描，打印报告，返回exit code（0=通过，1=失败）。"""
    _ensure_logging()
    root = Path(src_dir).expanduser().resolve()
    checks = {
        "network": scan_all(root),
        "hardcoded_terms": scan_hardcoded_terms(root),
        "bare_print": scan_bare_print(root),
    }
    _report(root, checks)
    return 1 if any(checks.values()) else 0


def main(argv: list[str] | None = None) -> int:
    """命令行入口，默认扫描项目 src 目录。"""
    parser = argparse.ArgumentParser(description="监小盒安全扫描")
    parser.add_argument(
        "src_dir",
        nargs="?",
        default=str(Path(__file__).resolve().parents[1] / "src"),
        help="要扫描的源码目录，默认项目 src/",
    )
    args = parser.parse_args(argv)
    return run_all_checks(Path(args.src_dir))


def _ensure_logging() -> None:
    if logging.getLogger().handlers:
        return
    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",
        stream=sys.stdout,
    )


def _report(src_dir: Path, checks: dict[str, dict[str, list[str]]]) -> None:
    _LOGGER.info("安全扫描目录：%s", src_dir)
    for check_name, findings in checks.items():
        if not findings:
            _LOGGER.info("[PASS] %s", check_name)
            continue
        _LOGGER.error("[FAIL] %s: %d 个文件存在问题", check_name, len(findings))
        for filepath, messages in findings.items():
            _LOGGER.error("  %s", filepath)
            for message in messages:
                _LOGGER.error("    - %s", message)


if __name__ == "__main__":
    raise SystemExit(main())

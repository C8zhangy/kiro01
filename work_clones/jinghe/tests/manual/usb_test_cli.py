"""USB 手动测试辅助脚本 CLI 入口。

用法：
    python tests/manual/usb_test_helpers.py --help
    python tests/manual/usb_test_helpers.py generate --target D:\\test_data --profile small
    python tests/manual/usb_test_helpers.py verify --a C:\\local --b D:\\usb
    python tests/manual/usb_test_helpers.py cleanup --path D:\\test_data
    python tests/manual/usb_test_helpers.py detect --path D:\\
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 确保能找到 usb_test_helpers（同目录）
sys.path.insert(0, str(Path(__file__).resolve().parent))

from usb_test_helpers import (  # noqa: E402
    cleanup,
    detect_filesystem,
    generate_test_data,
    verify_consistency,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="镜合 USB 手动测试辅助脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python usb_test_helpers.py generate --target D:\\test_data --profile small
  python usb_test_helpers.py verify --a C:\\local --b D:\\usb
  python usb_test_helpers.py cleanup --path D:\\test_data
  python usb_test_helpers.py detect --path D:\\
        """,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="生成测试数据")
    gen.add_argument("--target", required=True, type=Path, help="目标目录")
    gen.add_argument(
        "--profile", required=True,
        choices=["small", "mixed", "large"],
        help="数据规模：small/mixed/large",
    )

    ver = sub.add_parser("verify", help="校验 A/B 一致性")
    ver.add_argument("--a", required=True, type=Path, help="A 端目录")
    ver.add_argument("--b", required=True, type=Path, help="B 端目录")
    ver.add_argument("--ignore", nargs="*", default=[], help="忽略的文件名模式")

    cln = sub.add_parser("cleanup", help="清理测试目录")
    cln.add_argument("--path", required=True, type=Path, help="要清理的目录")
    cln.add_argument("--yes", action="store_true", help="跳过确认直接删除")

    det = sub.add_parser("detect", help="检测文件系统类型")
    det.add_argument("--path", required=True, type=Path, help="目标路径")

    return parser


def main() -> None:
    """CLI 主入口。"""
    parser = _build_parser()
    args = parser.parse_args()

    if args.command == "generate":
        generate_test_data(args.target, args.profile)

    elif args.command == "verify":
        result = verify_consistency(args.a, args.b, args.ignore)
        print("\n校验结果：")
        print(f"  一致文件数：{result['identical']}")
        print(f"  仅 A 端有：{len(result['only_a'])} 个")
        print(f"  仅 B 端有：{len(result['only_b'])} 个")
        print(f"  内容不同：{len(result['diff'])} 个")
        if result["only_a"]:
            print(f"\n  仅 A 端（前10）：{result['only_a'][:10]}")
        if result["only_b"]:
            print(f"\n  仅 B 端（前10）：{result['only_b'][:10]}")
        if result["diff"]:
            print(f"\n  内容不同（前10）：{result['diff'][:10]}")

    elif args.command == "cleanup":
        cleanup(args.path, force=args.yes)

    elif args.command == "detect":
        fs = detect_filesystem(args.path)
        print(f"文件系统类型：{fs}")


if __name__ == "__main__":
    main()

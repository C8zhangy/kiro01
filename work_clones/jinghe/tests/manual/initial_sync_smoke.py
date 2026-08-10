from __future__ import annotations

import logging
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.gui.initial_sync_dialog import InitialSyncDialog  # noqa: E402


def _write_files(folder: Path, prefix: str, count: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for idx in range(count):
        (folder / f"{prefix}_{idx}.txt").write_text(f"{prefix}-{idx}\n", encoding="utf-8")


def main() -> int:
    """Run a manual smoke test for InitialSyncDialog."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with tempfile.TemporaryDirectory(prefix="jinghe-initial-sync-") as tmp:
        base_dir = Path(tmp)
        folder_a = base_dir / "A"
        folder_b = base_dir / "B"
        _write_files(folder_a, "a", 10)
        _write_files(folder_b, "b", 5)
        logging.info("测试目录：%s", base_dir)
        logging.info("弹窗应显示 A=10 文件、B=5 文件，默认选中合集模式。")
        result = InitialSyncDialog(folder_a, folder_b).show()
        logging.info("用户选择结果：%s", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

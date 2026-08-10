from __future__ import annotations

import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.gui.dialogs import FolderPairDialog  # noqa: E402
from src.manager import SyncPair  # noqa: E402


class FakeManager:
    def __init__(self, base_dir: Path) -> None:
        self.pairs = {
            "pair-1": SyncPair(
                "pair-1",
                base_dir / "alpha",
                base_dir / "beta",
                True,
                False,
            )
        }
        self.calls: list[tuple[str, str, str]] = []
        self._next_id = 2

    def get_pairs(self) -> list[SyncPair]:
        return list(self.pairs.values())

    def add_pair(self, folder_a: Path, folder_b: Path) -> str:
        pair_id = f"pair-{self._next_id}"
        self._next_id += 1
        self.pairs[pair_id] = SyncPair(pair_id, folder_a, folder_b, True, False)
        self.calls.append(("add", str(folder_a), str(folder_b)))
        return pair_id

    def remove_pair(self, pair_id: str) -> None:
        self.pairs.pop(pair_id, None)
        self.calls.append(("remove", pair_id, ""))

    def reset_calls(self) -> None:
        self.calls.clear()


def _prepare_dirs(base_dir: Path) -> None:
    for name in ("alpha", "beta", "gamma", "delta"):
        (base_dir / name).mkdir(parents=True, exist_ok=True)


def main() -> int:
    """Run a manual smoke test for FolderPairDialog."""
    with tempfile.TemporaryDirectory(prefix="jinghe-dialog-") as tmp:
        base_dir = Path(tmp)
        _prepare_dirs(base_dir)
        manager = FakeManager(base_dir)
        print(f"测试目录：{base_dir}")
        print("操作建议：新增 gamma ↔ delta，删除 alpha ↔ beta，双击启用列，然后点确定。")
        FolderPairDialog(manager).show()
        print(f"确定后 manager 调用记录：{manager.calls}")
        manager.reset_calls()
        print("再次打开，请直接点取消或关闭窗口，应输出无变更。")
        FolderPairDialog(manager).show()
        print("无变更" if not manager.calls else f"取消后仍有调用：{manager.calls}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

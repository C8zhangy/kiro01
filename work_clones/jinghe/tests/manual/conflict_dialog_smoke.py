from __future__ import annotations

import logging
import sys
import threading
import time
import tkinter as tk
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.comparator import FileMetadata  # noqa: E402
from src.core.conflict import ConflictInfo  # noqa: E402
from src.gui.conflict_dialog import make_conflict_callback  # noqa: E402


def _make_conflict(index: int) -> ConflictInfo:
    meta_a = FileMetadata(f"demo_{index}.txt", 1024 + index, time.time(), False, False, 0)
    meta_b = FileMetadata(f"demo_{index}.txt", 4096 + index, time.time() - 30, False, False, 0)
    return ConflictInfo(
        f"demo_{index}.txt",
        Path("A") / f"demo_{index}.txt",
        Path("B") / f"demo_{index}.txt",
        meta_a,
        meta_b,
        "content_diff",
    )


def main() -> int:
    """Run a manual smoke test for the conflict dialog callback."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    root = tk.Tk()
    root.title("ConflictDialog smoke")
    callback = make_conflict_callback(root)
    tk.Label(root, text="后台线程将触发 3 次冲突。第二次可勾选应用相同选择。").pack(padx=20, pady=20)

    def worker() -> None:
        for index in range(1, 4):
            result = callback(_make_conflict(index))
            logging.info("第 %s 次冲突结果：%s", index, result.value)
        root.after(0, root.destroy)

    root.after(500, lambda: threading.Thread(target=worker, daemon=True).start())
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

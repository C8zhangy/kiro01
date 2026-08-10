from __future__ import annotations

import logging
import sys
import tkinter as tk
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.gui.exclude_dialog import ExcludeRulesDialog  # noqa: E402


class FakeConfig:
    def __init__(self) -> None:
        self.patterns = ["*.tmp", "*.swp", "*.镜合tmp"]

    def get(self, key: str, default=None):
        return list(self.patterns) if key == "exclude.patterns" else default

    def set(self, key: str, value) -> None:
        if key == "exclude.patterns":
            self.patterns = list(value)
            logging.info("config.set(%s, %s)", key, value)


def main() -> int:
    """Run a manual smoke test for ExcludeRulesDialog."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    root = tk.Tk()
    root.withdraw()
    config = FakeConfig()
    logging.info("第一次打开：测试添加、删除、恢复默认，然后点确定。")
    ExcludeRulesDialog(config, parent=root).show()
    logging.info("确定后的规则：%s", config.patterns)
    logging.info("第二次打开：直接取消，应保持上一轮规则。")
    before = list(config.patterns)
    ExcludeRulesDialog(config, parent=root).show()
    logging.info("取消后规则未变：%s", before == config.patterns)
    root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

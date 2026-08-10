from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.gui.tray import TrayIcon  # noqa: E402


def main() -> int:
    """Run a manual tray icon smoke test."""
    icon_path = ROOT / "assets" / "icons" / "idle.ico"
    tray = TrayIcon(
        icon_path,
        tooltip="镜合 测试",
        on_left_click=lambda: print("[左键]"),
        on_double_click=lambda: print("[双击]"),
        on_right_click=lambda: print("[右键]"),
    )
    try:
        tray.show()
        print("托盘图标已启动；按 Ctrl+C 退出。")
        tray.run()
    except KeyboardInterrupt:
        tray.stop()
    finally:
        tray.hide()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.gui.tray import TrayIcon  # noqa: E402


LOG_FORMAT = "%(asctime)s | notify_smoke | %(levelname)s | %(message)s"


def main() -> int:
    """Run a manual tray notification smoke test."""
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, datefmt="%Y-%m-%d %H:%M:%S")
    log = logging.getLogger("notify_smoke")
    icon_path = ROOT / "assets" / "icons" / "idle.ico"
    tray = TrayIcon(icon_path, tooltip="镜合 通知测试")

    def send_notifications() -> None:
        tray.notify("镜合", "托盘气泡通知 smoke 测试")
        tray.notify("镜合", "托盘气泡通知 smoke 测试")
        tray.notify("镜合 警告", "这是一条 warning 类型通知", icon_type="warning")

    timer = threading.Timer(0.5, send_notifications)
    timer.daemon = True
    try:
        tray.show()
        timer.start()
        log.info("托盘通知测试已启动；按 Ctrl+C 退出。")
        tray.run()
    except KeyboardInterrupt:
        tray.stop()
    finally:
        timer.cancel()
        tray.hide()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

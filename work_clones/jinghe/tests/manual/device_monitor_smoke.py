from __future__ import annotations

import logging
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config  # noqa: E402
from src.device_monitor import DeviceMonitor  # noqa: E402
from src.manager import SyncManager  # noqa: E402
from src.state import SyncState  # noqa: E402


LOG_FORMAT = "%(asctime)s | device_monitor_smoke | %(levelname)s | %(message)s"


class LogTray:
    def notify(
        self,
        title: str,
        message: str,
        icon_type: str = "info",
        timeout_seconds: int = 5,
    ) -> bool:
        logging.getLogger("device_monitor_smoke").info(
            "notify title=%s icon=%s timeout=%s message=%s",
            title,
            icon_type,
            timeout_seconds,
            message.replace("\n", " | "),
        )
        return True


def wait_until(predicate, timeout: float = 8.0, interval: float = 0.1) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return
        time.sleep(interval)
    raise TimeoutError("condition was not met before timeout")


def main() -> int:
    """Run a manual smoke test by temporarily moving one sync folder away."""
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, datefmt="%Y-%m-%d %H:%M:%S")
    log = logging.getLogger("device_monitor_smoke")

    with tempfile.TemporaryDirectory(prefix="jinghe-device-monitor-") as tmp:
        root = Path(tmp)
        folder_a = root / "a"
        folder_b = root / "b"
        folder_b_offline = root / "b.offline"
        folder_a.mkdir()
        folder_b.mkdir()

        config = Config(root / "app.toml")
        config.load()
        config.set("sync.mode", "auto")
        state = SyncState(root / "state.json")
        state.load()
        manager = SyncManager(config, state)
        monitor = DeviceMonitor(manager, LogTray(), interval=1)

        try:
            manager.start()
            pair_id = manager.add_pair(folder_a, folder_b)
            wait_until(lambda: state.get_pair(pair_id).initial_sync_done)
            monitor.start()

            log.info("模拟断开：%s -> %s", folder_b, folder_b_offline)
            folder_b.rename(folder_b_offline)
            wait_until(lambda: pair_id in monitor.get_disconnected_pairs())

            log.info("模拟重连：%s -> %s", folder_b_offline, folder_b)
            folder_b_offline.rename(folder_b)
            wait_until(lambda: pair_id not in monitor.get_disconnected_pairs())
            log.info("设备监控 smoke 测试完成")
        finally:
            monitor.stop()
            manager.shutdown(timeout=1.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config  # noqa: E402
from src.gui.tray_app import TrayApp  # noqa: E402
from src.manager import SyncManager  # noqa: E402
from src.state import SyncState  # noqa: E402


def main() -> int:
    """Run a manual TrayApp smoke test."""
    tmp_dir = ROOT / ".pytest_cache" / "tray-app-smoke"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    config = Config(tmp_dir / "app.toml")
    config.load()
    state = SyncState(tmp_dir / "state.json")
    state.load()
    manager = SyncManager(config, state)
    manager.start()
    app = TrayApp(
        manager,
        config,
        ROOT / "assets" / "icons",
        on_double_click=lambda: print("[双击触发]"),
    )
    try:
        app.run()
    except KeyboardInterrupt:
        app.stop()
    finally:
        manager.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

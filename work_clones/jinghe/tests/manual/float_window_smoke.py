from __future__ import annotations

import itertools
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from src.gui.float_window import FloatWindow, StatsSnapshot  # noqa: E402


def _prepare_frames(anim_dir: Path) -> None:
    colors = {
        "idle": (140, 140, 140),
        "syncing": (40, 130, 230),
        "paused": (235, 190, 45),
        "error": (220, 60, 60),
    }
    for state, base in colors.items():
        state_dir = anim_dir / state
        state_dir.mkdir(parents=True, exist_ok=True)
        for idx in range(5):
            factor = 0.75 + idx * 0.06
            color = tuple(min(255, int(channel * factor)) for channel in base)
            image = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            draw.ellipse((12, 12, 84, 84), fill=color + (230,), outline=(255, 255, 255, 220), width=3)
            image.save(state_dir / f"frame_{idx}.png")


def main() -> int:
    """Run a manual floating window smoke test."""
    anim_dir = ROOT / "assets" / "anim"
    _prepare_frames(anim_dir)
    states = itertools.cycle(["idle", "syncing", "paused", "error"])
    current = {"state": next(states), "count": 0}

    def state_provider() -> str:
        return current["state"]

    def stats_provider() -> StatsSnapshot:
        return StatsSnapshot(current["count"], "2026-05-19 10:00:00")

    window = FloatWindow(anim_dir, state_provider, stats_provider)
    window.run_threaded()
    for _ in range(12):
        time.sleep(0.5)
        current["state"] = next(states)
        current["count"] += 1
    window.close()
    time.sleep(0.5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

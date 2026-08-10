from pathlib import Path

import pytest

from src.gui import float_window as fw_mod
from src.gui.float_window import (
    ANIM_INTERVAL_MS,
    MARGIN_BOTTOM,
    MARGIN_RIGHT,
    STATE_IDLE,
    STATE_SYNCING,
    STATS_INTERVAL_MS,
    WINDOW_H,
    WINDOW_W,
    FloatWindow,
    StatsSnapshot,
)


class FakeImage:
    def convert(self, mode: str):
        self.mode = mode
        return self


class FakeRoot:
    def __init__(self) -> None:
        self.exists = True
        self.after_calls = []
        self.attributes_calls = []
        self.geometry_value = ""
        self.overrideredirect_value = None

    def withdraw(self) -> None:
        pass

    def overrideredirect(self, value: bool) -> None:
        self.overrideredirect_value = value

    def attributes(self, *args):
        self.attributes_calls.append(args)

    def winfo_screenwidth(self) -> int:
        return 1024

    def winfo_screenheight(self) -> int:
        return 768

    def geometry(self, value: str) -> None:
        self.geometry_value = value

    def bind(self, event: str, callback) -> None:
        self.bound = (event, callback)

    def deiconify(self) -> None:
        pass

    def after(self, delay: int, callback) -> None:
        self.after_calls.append((delay, callback))
        if delay == 0:
            callback()

    def destroy(self) -> None:
        self.exists = False

    def winfo_exists(self) -> bool:
        return self.exists

    def mainloop(self) -> None:
        pass


class FakeCanvas:
    instances = []

    def __init__(self, root, **kwargs) -> None:
        self.root = root
        self.kwargs = kwargs
        self.deleted = []
        self.images = []
        self.texts = []
        FakeCanvas.instances.append(self)

    def pack(self) -> None:
        pass

    def delete(self, tag: str) -> None:
        self.deleted.append(tag)

    def create_image(self, x: int, y: int, image, tags: str) -> None:
        self.images.append((x, y, image, tags))

    def create_text(self, *args, **kwargs) -> None:
        self.texts.append((args, kwargs))


@pytest.fixture
def anim_dir(tmp_path: Path) -> Path:
    for state in ("idle", "syncing", "paused", "error"):
        state_dir = tmp_path / state
        state_dir.mkdir()
        (state_dir / "frame_0.png").write_bytes(b"png")
    return tmp_path


@pytest.fixture
def mock_gui(monkeypatch):
    FakeCanvas.instances = []
    root = FakeRoot()
    monkeypatch.setattr(fw_mod.tk, "Tk", lambda: root)
    monkeypatch.setattr(fw_mod.tk, "Canvas", FakeCanvas)
    monkeypatch.setattr(fw_mod.Image, "open", lambda path: FakeImage())
    monkeypatch.setattr(fw_mod.ImageTk, "PhotoImage", lambda image, master=None: f"photo-{id(image)}")
    return root


def make_window(anim_dir: Path) -> FloatWindow:
    return FloatWindow(anim_dir, lambda: STATE_IDLE, lambda: StatsSnapshot(3, "2026-05-19 10:00:00"))


def test_stats_snapshot_fields() -> None:
    snapshot = StatsSnapshot(today_count=3, last_sync="now")

    assert snapshot.today_count == 3
    assert snapshot.last_sync == "now"


def test_missing_anim_dir_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        make_window(tmp_path / "missing")


def test_missing_idle_dir_raises(tmp_path: Path) -> None:
    tmp_path.mkdir(exist_ok=True)

    with pytest.raises(FileNotFoundError):
        make_window(tmp_path)


def test_idle_without_frames_raises(tmp_path: Path) -> None:
    (tmp_path / "idle").mkdir()

    with pytest.raises(FileNotFoundError):
        make_window(tmp_path)


def test_missing_optional_state_warns(tmp_path: Path, caplog) -> None:
    (tmp_path / "idle").mkdir()
    (tmp_path / "idle" / "frame_0.png").write_bytes(b"png")

    make_window(tmp_path)

    assert "fallback 到 idle" in caplog.text


def test_safe_get_state_accepts_valid_state(anim_dir: Path) -> None:
    window = make_window(anim_dir)

    assert window._safe_get_state() == STATE_IDLE


def test_safe_get_state_rejects_unknown(anim_dir: Path) -> None:
    window = FloatWindow(anim_dir, lambda: "weird", lambda: StatsSnapshot(0, ""))

    assert window._safe_get_state() == STATE_IDLE


def test_safe_get_state_handles_exception(anim_dir: Path) -> None:
    window = FloatWindow(
        anim_dir,
        lambda: (_ for _ in ()).throw(RuntimeError("boom")),
        lambda: StatsSnapshot(0, ""),
    )

    assert window._safe_get_state() == STATE_IDLE


def test_build_window_configures_geometry(anim_dir: Path, mock_gui) -> None:
    window = make_window(anim_dir)

    window._build_window()

    assert mock_gui.overrideredirect_value is True
    assert ("-topmost", True) in mock_gui.attributes_calls
    assert mock_gui.geometry_value == (
        f"{WINDOW_W}x{WINDOW_H}+{1024 - WINDOW_W - MARGIN_RIGHT}+"
        f"{768 - WINDOW_H - MARGIN_BOTTOM}"
    )
    assert FakeCanvas.instances[-1].kwargs["width"] == WINDOW_W
    assert FakeCanvas.instances[-1].kwargs["height"] == WINDOW_H


def test_load_frames_falls_back_to_idle(tmp_path: Path, mock_gui) -> None:
    (tmp_path / "idle").mkdir()
    (tmp_path / "idle" / "frame_0.png").write_bytes(b"png")
    window = make_window(tmp_path)

    window._load_frames()

    assert window.frames[STATE_SYNCING][0] == window.frames[STATE_IDLE][0]


def test_stats_loop_provider_failure_uses_placeholder(anim_dir: Path, mock_gui) -> None:
    window = FloatWindow(
        anim_dir,
        lambda: STATE_IDLE,
        lambda: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    window.root = mock_gui
    window.canvas = FakeCanvas(mock_gui)
    window._closed = False

    window._stats_loop()

    text = window.canvas.texts[-1][1]["text"]
    assert "—" in text
    assert mock_gui.after_calls[-1][0] == STATS_INTERVAL_MS


def test_close_before_run_is_idempotent(anim_dir: Path) -> None:
    window = make_window(anim_dir)

    window.close()
    window.close()

    assert window.is_alive() is False


def test_close_uses_after(anim_dir: Path, mock_gui) -> None:
    window = make_window(anim_dir)
    window.root = mock_gui
    window._closed = False

    window.close()

    assert mock_gui.after_calls[0][0] == 0
    assert window.is_alive() is False


def test_run_threaded_reuses_live_thread(monkeypatch, anim_dir: Path) -> None:
    starts = []

    class FakeThread:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

        def start(self) -> None:
            starts.append(self)

        def is_alive(self) -> bool:
            return True

    monkeypatch.setattr(fw_mod.threading, "Thread", FakeThread)
    window = make_window(anim_dir)

    window.run_threaded()
    window.run_threaded()

    assert len(starts) == 1
    assert starts[0].kwargs["daemon"] is True


def test_anim_loop_resets_frame_on_state_change(anim_dir: Path, mock_gui) -> None:
    states = [STATE_IDLE, STATE_SYNCING]
    window = FloatWindow(anim_dir, lambda: states[0], lambda: StatsSnapshot(0, ""))
    window.root = mock_gui
    window.canvas = FakeCanvas(mock_gui)
    window.frames = {STATE_IDLE: ["idle0", "idle1"], STATE_SYNCING: ["sync0"]}
    window._closed = False
    window.frame_idx = 1

    window._anim_loop()
    states[0] = STATE_SYNCING
    window._anim_loop()

    assert window.canvas.images[-1][2] == "sync0"
    assert window.frame_idx == 0
    assert mock_gui.after_calls[-1][0] == ANIM_INTERVAL_MS

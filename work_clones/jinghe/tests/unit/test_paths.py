import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from utils.paths import (  # noqa: E402
    APP_NAME,
    LONG_PATH_PREFIX,
    UNC_LONG_PREFIX,
    get_app_data_dir,
    get_config_path,
    get_log_dir,
    get_state_path,
    normalize_path,
    to_long_path,
)


def test_constants() -> None:
    assert APP_NAME == "镜合"
    assert LONG_PATH_PREFIX == "\\\\?\\"
    assert UNC_LONG_PREFIX == "\\\\?\\UNC\\"


def test_long_path_basic() -> None:
    assert to_long_path("C:\\foo\\bar") == "\\\\?\\C:\\foo\\bar"


def test_long_path_unc() -> None:
    assert to_long_path("\\\\server\\share") == "\\\\?\\UNC\\server\\share"


def test_long_path_idempotent() -> None:
    assert to_long_path("\\\\?\\C:\\foo") == "\\\\?\\C:\\foo"


def test_long_path_empty_raises() -> None:
    with pytest.raises(ValueError, match="路径不能为空"):
        to_long_path("")


def test_long_path_relative() -> None:
    result = to_long_path("foo\\bar")
    assert result.startswith("\\\\?\\")
    assert "foo\\bar" in result


def test_app_data_dir_created(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))

    d = get_app_data_dir()

    assert d.exists() and d.is_dir()
    assert d.name == "镜合"


def test_log_dir_created(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))

    d = get_log_dir()

    assert d.exists() and d.is_dir()
    assert d.name == "logs"


def test_config_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))

    path = get_config_path()

    assert path.parts[-2:] == ("config", "app.toml")
    assert path.parent.exists() and path.parent.is_dir()
    assert not path.exists()


def test_state_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))

    path = get_state_path()

    assert path.name == "sync_state.json"
    assert path.parent.exists() and path.parent.is_dir()
    assert not path.exists()


def test_normalize_strips_prefix() -> None:
    result = normalize_path("\\\\?\\C:\\foo\\bar")

    assert not str(result).startswith("\\\\?\\")
    assert result.is_absolute()

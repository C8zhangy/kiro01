from __future__ import annotations

from pathlib import Path

import pytest

from src import startup


class FakeKey:
    def __init__(self, registry: FakeRegistry) -> None:
        self.registry = registry
        self.closed = False

    def __enter__(self) -> FakeKey:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.closed = True


class FakeRegistry:
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.opened_keys: list[FakeKey] = []
        self.open_error: OSError | None = None

    def OpenKey(
        self,
        root: str,
        path: str,
        reserved: int = 0,
        access: int = 0,
    ) -> FakeKey:
        if self.open_error is not None:
            raise self.open_error
        assert root == self.HKEY_CURRENT_USER
        assert path == startup.REG_PATH
        assert reserved == 0
        key = FakeKey(self)
        self.opened_keys.append(key)
        return key

    def QueryValueEx(self, key: FakeKey, name: str) -> tuple[str, int]:
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], self.REG_SZ

    def SetValueEx(
        self,
        key: FakeKey,
        name: str,
        reserved: int,
        value_type: int,
        value: str,
    ) -> None:
        assert reserved == 0
        assert value_type == self.REG_SZ
        self.values[name] = value

    def DeleteValue(self, key: FakeKey, name: str) -> None:
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]

    def assert_all_closed(self) -> None:
        assert self.opened_keys
        assert all(key.closed for key in self.opened_keys)


@pytest.fixture()
def fake_winreg(monkeypatch: pytest.MonkeyPatch) -> FakeRegistry:
    registry = FakeRegistry()
    monkeypatch.setattr(startup, "winreg", registry)
    return registry


def set_frozen(monkeypatch: pytest.MonkeyPatch, value: bool) -> None:
    monkeypatch.setattr(startup.sys, "frozen", value, raising=False)


def test_is_enabled_returns_false_when_value_missing(fake_winreg: FakeRegistry) -> None:
    assert startup.is_enabled() is False
    fake_winreg.assert_all_closed()


def test_is_enabled_returns_true_when_value_exists(fake_winreg: FakeRegistry) -> None:
    fake_winreg.values[startup.APP_NAME] = '"C:\\App\\jinghe.exe" --silent'

    assert startup.is_enabled() is True
    fake_winreg.assert_all_closed()


def test_enable_writes_quoted_silent_command(
    fake_winreg: FakeRegistry,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    set_frozen(monkeypatch, True)
    exe_path = tmp_path / "Program Files" / "镜合 App.exe"
    exe_path.parent.mkdir()

    assert startup.enable(exe_path) is True

    expected = f'"{exe_path.resolve()}" --silent'
    assert fake_winreg.values[startup.APP_NAME] == expected
    assert fake_winreg.values[startup.APP_NAME].startswith('"')
    assert '" --silent' in fake_winreg.values[startup.APP_NAME]
    fake_winreg.assert_all_closed()


def test_enable_returns_false_in_development_mode(
    fake_winreg: FakeRegistry,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    set_frozen(monkeypatch, False)

    assert startup.enable(tmp_path / "jinghe.exe") is False
    assert fake_winreg.values == {}
    assert fake_winreg.opened_keys == []


def test_disable_deletes_existing_value(fake_winreg: FakeRegistry) -> None:
    fake_winreg.values[startup.APP_NAME] = '"C:\\App\\jinghe.exe" --silent'

    assert startup.disable() is True
    assert startup.is_enabled() is False
    fake_winreg.assert_all_closed()


def test_disable_returns_false_when_value_missing(fake_winreg: FakeRegistry) -> None:
    assert startup.disable() is False
    fake_winreg.assert_all_closed()


def test_is_path_outdated_returns_false_for_same_path(
    fake_winreg: FakeRegistry,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    exe_path = tmp_path / "jinghe.exe"
    monkeypatch.setattr(startup.sys, "executable", str(exe_path))
    fake_winreg.values[startup.APP_NAME] = f'"{exe_path.resolve()}" --silent'

    assert startup.is_path_outdated() is False
    fake_winreg.assert_all_closed()


def test_is_path_outdated_returns_true_for_different_path(
    fake_winreg: FakeRegistry,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    current_path = tmp_path / "current.exe"
    old_path = tmp_path / "old.exe"
    monkeypatch.setattr(startup.sys, "executable", str(current_path))
    fake_winreg.values[startup.APP_NAME] = f'"{old_path.resolve()}" --silent'

    assert startup.is_path_outdated() is True
    fake_winreg.assert_all_closed()


def test_is_path_outdated_returns_false_when_value_missing(
    fake_winreg: FakeRegistry,
) -> None:
    assert startup.is_path_outdated() is False
    fake_winreg.assert_all_closed()


def test_is_frozen_returns_false_in_development_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(startup.sys, "frozen", raising=False)

    assert startup.is_frozen() is False


def test_get_current_exe_path_returns_absolute_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    exe_path = tmp_path / "python.exe"
    monkeypatch.setattr(startup.sys, "executable", str(exe_path))

    result = startup.get_current_exe_path()

    assert isinstance(result, Path)
    assert result.is_absolute()

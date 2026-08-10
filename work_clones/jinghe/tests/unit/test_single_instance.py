from types import SimpleNamespace

import pytest

import src.single_instance as single_instance
from src.single_instance import ERROR_ALREADY_EXISTS, MUTEX_NAME, SingleInstance


class FakeKernel32:
    def __init__(self, create_error: int = 0, handle: int = 100) -> None:
        self.create_error = create_error
        self.handle = handle
        self.last_error = 0
        self.create_args = None
        self.closed_handles = []

    def SetLastError(self, value: int) -> None:
        self.last_error = value

    def CreateMutexW(self, attributes, initial_owner: bool, name: str) -> int:
        self.create_args = (attributes, initial_owner, name)
        self.last_error = self.create_error
        return self.handle

    def GetLastError(self) -> int:
        return self.last_error

    def CloseHandle(self, handle: int) -> bool:
        self.closed_handles.append(handle)
        return True


@pytest.fixture()
def win32_mutex(monkeypatch):
    kernel32 = FakeKernel32()
    monkeypatch.setattr(single_instance.sys, "platform", "win32")
    monkeypatch.setattr(
        single_instance.ctypes,
        "windll",
        SimpleNamespace(kernel32=kernel32),
        raising=False,
    )
    return kernel32


def test_acquire_first_instance_returns_true(win32_mutex: FakeKernel32) -> None:
    instance = SingleInstance()

    assert instance.acquire() is True

    assert instance.is_running is False
    assert win32_mutex.create_args == (None, False, MUTEX_NAME)


def test_acquire_existing_instance_returns_false(win32_mutex: FakeKernel32) -> None:
    win32_mutex.create_error = ERROR_ALREADY_EXISTS
    instance = SingleInstance()

    assert instance.acquire() is False

    assert instance.is_running is True


def test_release_closes_handle_and_is_idempotent(win32_mutex: FakeKernel32) -> None:
    instance = SingleInstance()
    instance.acquire()

    instance.release()
    instance.release()

    assert win32_mutex.closed_handles == [100]


def test_non_windows_acquire_is_noop(monkeypatch) -> None:
    monkeypatch.setattr(single_instance.sys, "platform", "linux")
    instance = SingleInstance()

    assert instance.acquire() is True
    assert instance.is_running is False

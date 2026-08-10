"""TOML configuration loading, saving, dot-path access, and change listeners."""

from __future__ import annotations

import copy
import logging
import os
import sys
import tomllib
from pathlib import Path
from typing import Any, Callable

from src.utils.paths import get_config_path

try:
    import tomli_w
except ModuleNotFoundError:
    venv_site = Path(__file__).resolve().parents[1] / ".venv" / "Lib" / "site-packages"
    if venv_site.exists():
        sys.path.insert(0, str(venv_site))
        import tomli_w
    else:
        raise


def get_default_config() -> dict[str, Any]:
    """返回内嵌的默认配置字典。

    Returns:
        完整的默认配置字典（嵌套结构）。
    """
    return {
        "sync": {
            "mode": "auto",
            "conflict_strategy": "timestamp",
            "debounce_seconds": 1.0,
            "failure_threshold": 0.05,
            "max_concurrent_copies": 2,
            "chunk_size": 4194304,
            "reconnect_probe_interval": 5,
        },
        "paths": {
            "folder_a": "",
            "folder_b": "",
        },
        "delete": {
            "strategy": "recycle",
        },
        "logging": {
            "level": "INFO",
            "max_size_mb": 10,
            "backup_count": 5,
        },
        "exclude": {
            "patterns": [
                "*.tmp",
                "*.swp",
                "~$*",
                "Thumbs.db",
                ".DS_Store",
                "desktop.ini",
            ],
        },
    }


class Config:
    """TOML 配置管理器。

    职责：加载、保存、点号路径访问、变更通知。
    """

    def __init__(self, path: Path | None = None) -> None:
        """初始化配置管理器。

        Args:
            path: 配置文件路径。None 时使用 get_config_path() 默认路径。
        """
        self.path = path if path is not None else get_config_path()
        self._data: dict[str, Any] = {}
        self._listeners: dict[str, list[Callable[[Any], None]]] = {}
        self._notifying: set[str] = set()

    def load(self) -> None:
        """加载配置文件。

        文件不存在时写入默认配置；TOML 损坏时备份为 .bak 并恢复默认配置。
        """
        if not self.path.exists():
            self._data = get_default_config()
            self.save()
            return

        try:
            with self.path.open("rb") as f:
                self._data = tomllib.load(f)
        except tomllib.TOMLDecodeError:
            logging.error("配置文件损坏，已备份并恢复默认配置：%s", self.path)
            backup_path = self.path.with_suffix(self.path.suffix + ".bak")
            os.replace(self.path, backup_path)
            self._data = get_default_config()
            self.save()

    def save(self) -> None:
        """原子保存配置到磁盘。

        Raises:
            OSError: 写入失败时。
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp_path.write_text(tomli_w.dumps(self._data), encoding="utf-8")
        os.replace(tmp_path, self.path)

    def get(self, key: str, default: Any = None) -> Any:
        """通过点号路径获取配置值。

        Args:
            key: 点号分隔的路径，如 'sync.mode'。
            default: key 不存在时返回的默认值。

        Returns:
            配置值，或 default。
        """
        current: Any = self._data
        for part in key.split("."):
            if not isinstance(current, dict) or part not in current:
                return default
            current = current[part]
        return current

    def set(self, key: str, value: Any) -> None:
        """设置配置值并持久化。

        Args:
            key: 点号分隔的路径。
            value: 要设置的值（必须是 TOML 支持的类型）。
        """
        parts = key.split(".")
        current = self._data
        for part in parts[:-1]:
            child = current.setdefault(part, {})
            if not isinstance(child, dict):
                child = {}
                current[part] = child
            current = child
        current[parts[-1]] = value
        self.save()
        self._notify(key, value)

    def on_change(self, key: str, callback: Callable[[Any], None]) -> None:
        """注册配置变更监听器。

        Args:
            key: 要监听的点号路径。
            callback: 值变更时的回调函数。
        """
        self._listeners.setdefault(key, []).append(callback)

    def _notify(self, key: str, value: Any) -> None:
        if key in self._notifying:
            return

        callbacks = self._listeners.get(key, [])
        if not callbacks:
            return

        self._notifying.add(key)
        try:
            for callback in callbacks:
                callback(value)
        finally:
            self._notifying.remove(key)

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


CONFIG_FILE = "config.toml"
SETTINGS_FILE = "settings.toml"
TEMPLATE_FILES = ("templates_personal.yaml", "templates_corporate.yaml")
DEFAULT_FILES = {
    CONFIG_FILE: "default_config.toml",
    SETTINGS_FILE: "default_settings.toml",
}
MISSING = object()


@dataclass(frozen=True)
class RetrievalConfig:
    """检索相关配置"""

    interval_seconds: int
    base_url: str
    timeout: int


@dataclass(frozen=True)
class SalaryRulesConfig:
    """工资识别安全规则（条件来自配置，不硬编码）"""

    keywords: list[str]
    min_amount: float


@dataclass(frozen=True)
class TraceConfig:
    """追溯配置"""

    enabled: bool
    retention_days: int


@dataclass(frozen=True)
class SettingsConfig:
    """settings.toml 完整映射"""

    retrieval: RetrievalConfig
    safety_rules_salary: SalaryRulesConfig
    trace: TraceConfig


@dataclass(frozen=True)
class AppConfig:
    """config.toml 完整映射"""

    app_name: str
    data_dir: Path
    log_level: str


@dataclass(frozen=True)
class LoadedConfig:
    """配置加载结果（不可变）"""

    app: AppConfig
    settings: SettingsConfig


def load_config(config_dir: Path | None = None) -> LoadedConfig:
    """
    只读加载 config.toml + settings.toml。
    文件不存在时自动生成默认模板。
    """
    root_dir = _resolve_config_dir(config_dir)
    _ensure_default_files(root_dir)
    app_data = _load_toml(root_dir / CONFIG_FILE)
    settings_data = _load_toml(root_dir / SETTINGS_FILE)
    return LoadedConfig(
        app=_build_app_config(app_data, root_dir),
        settings=_build_settings_config(settings_data),
    )


def _ensure_default_files(config_dir: Path) -> None:
    """缺失文件时生成默认模板（含 templates_*.yaml）。"""
    config_dir.mkdir(parents=True, exist_ok=True)
    for target_name, source_name in DEFAULT_FILES.items():
        _write_if_missing(config_dir / target_name, _read_default_text(source_name))
    for template_name in TEMPLATE_FILES:
        _write_if_missing(config_dir / template_name, "")


def _resolve_config_dir(config_dir: Path | None) -> Path:
    if config_dir is None:
        if getattr(sys, "frozen", False):
            return Path(sys.executable).parent
        return Path(__file__).resolve().parents[2]
    return Path(config_dir).expanduser().resolve()


def _read_default_text(source_name: str) -> str:
    source_path = Path(__file__).with_name(source_name)
    try:
        return source_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"默认配置模板读取失败：{source_path}") from exc


def _write_if_missing(target_path: Path, content: str) -> None:
    if target_path.exists():
        return
    tmp_path = target_path.with_name(f".{target_path.name}.tmp")
    try:
        tmp_path.write_text(content, encoding="utf-8")
        if target_path.exists():
            tmp_path.unlink()
            return
        os.replace(tmp_path, target_path)
    except OSError as exc:
        raise RuntimeError(f"默认配置文件写入失败：{target_path}") from exc


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as file_obj:
            data = tomllib.load(file_obj)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"TOML 格式错误：{path}: {exc}") from exc
    except OSError as exc:
        raise RuntimeError(f"配置文件读取失败：{path}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"TOML 根节点必须是对象：{path}")
    return data


def _build_app_config(data: dict[str, Any], config_dir: Path) -> AppConfig:
    data_dir = Path(_required_str(data, "data_dir", CONFIG_FILE)).expanduser()
    if not data_dir.is_absolute():
        data_dir = config_dir / data_dir
    return AppConfig(
        app_name=_required_str(data, "app_name", CONFIG_FILE),
        data_dir=data_dir,
        log_level=_required_str(data, "log_level", CONFIG_FILE),
    )


def _build_settings_config(data: dict[str, Any]) -> SettingsConfig:
    retrieval = _required_table(data, "retrieval", SETTINGS_FILE)
    salary = _required_table(data, "safety_rules.salary", SETTINGS_FILE)
    trace = _required_table(data, "trace", SETTINGS_FILE)
    return SettingsConfig(
        retrieval=RetrievalConfig(
            interval_seconds=_required_int(
                retrieval, "interval_seconds", "settings.toml.retrieval"
            ),
            base_url=_required_str(retrieval, "base_url", "settings.toml.retrieval"),
            timeout=_required_int(retrieval, "timeout", "settings.toml.retrieval"),
        ),
        safety_rules_salary=SalaryRulesConfig(
            keywords=_required_str_list(
                salary, "keywords", "settings.toml.safety_rules.salary"
            ),
            min_amount=_required_float(
                salary, "min_amount", "settings.toml.safety_rules.salary"
            ),
        ),
        trace=TraceConfig(
            enabled=_required_bool(trace, "enabled", "settings.toml.trace"),
            retention_days=_required_int(
                trace, "retention_days", "settings.toml.trace"
            ),
        ),
    )


def _required_table(data: dict[str, Any], key_path: str, context: str) -> dict[str, Any]:
    current: Any = data
    for key in key_path.split("."):
        if not isinstance(current, dict):
            raise ValueError(f"配置节类型错误：{context}.{key_path}")
        current = current.get(key, MISSING)
        if current is MISSING:
            raise ValueError(f"缺少配置节：{context}.{key_path}")
    if not isinstance(current, dict):
        raise ValueError(f"配置节类型错误：{context}.{key_path}")
    return current


def _required_value(data: dict[str, Any], key: str, context: str) -> Any:
    value = data.get(key, MISSING)
    if value is MISSING:
        raise ValueError(f"缺少配置项：{context}.{key}")
    return value


def _required_str(data: dict[str, Any], key: str, context: str) -> str:
    value = _required_value(data, key, context)
    if not isinstance(value, str):
        raise ValueError(f"配置项必须为字符串：{context}.{key}")
    return value


def _required_int(data: dict[str, Any], key: str, context: str) -> int:
    value = _required_value(data, key, context)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"配置项必须为整数：{context}.{key}")
    return value


def _required_float(data: dict[str, Any], key: str, context: str) -> float:
    value = _required_value(data, key, context)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"配置项必须为数字：{context}.{key}")
    return float(value)


def _required_bool(data: dict[str, Any], key: str, context: str) -> bool:
    value = _required_value(data, key, context)
    if not isinstance(value, bool):
        raise ValueError(f"配置项必须为布尔值：{context}.{key}")
    return value


def _required_str_list(data: dict[str, Any], key: str, context: str) -> list[str]:
    value = _required_value(data, key, context)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"配置项必须为字符串列表：{context}.{key}")
    return list(value)

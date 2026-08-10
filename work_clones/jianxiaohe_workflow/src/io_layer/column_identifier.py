"""列识别与锚定模块（步骤 2.2）：精确锚定、指纹识别、缓存覆盖。"""
from __future__ import annotations

import sqlite3
import unicodedata
from typing import Any

from src.bootstrap.logging_center import get_logger
from src.io_layer.column_fingerprint import fingerprint_column
from src.io_layer.column_identifier_types import (
    ColumnIdentifyResult,
    ColumnMatch,
    ColumnRole,
    MissingRequiredColumnsError,
)

# 重新导出，保持公开接口不变
__all__ = ["ColumnRole", "ColumnMatch", "ColumnIdentifyResult", "MissingRequiredColumnsError",
           "identify_columns", "save_column_override", "load_column_overrides"]

_LOGGER = get_logger(__name__)

CONFIDENCE_THRESHOLD = 0.7
_FINGERPRINT_SAMPLE_ROWS = 20

_ANCHOR_MAP: dict[str, ColumnRole] = {
    "*交易类型": ColumnRole.TRANSACTION_TYPE,
    "*交易信息": ColumnRole.TRANSACTION_INFO,
    "银行": ColumnRole.BANK,
    "银行名称": ColumnRole.BANK,
    "交易对方名称": ColumnRole.COUNTERPARTY,
    "对方名称": ColumnRole.COUNTERPARTY,
    "对方姓名": ColumnRole.COUNTERPARTY,
}

_AUX_KEYWORDS = ("姓名", "名称", "单位", "账户名", "户名")

_REQUIRED_ROLES: frozenset[ColumnRole] = frozenset(
    {
        ColumnRole.TRANSACTION_TYPE,
        ColumnRole.TRANSACTION_INFO,
        ColumnRole.BANK,
        ColumnRole.COUNTERPARTY,
    }
)


# ── 公开接口 ──────────────────────────────────────────────────────────────


def identify_columns(
    sheet: Any,
    header_row: int,
    conn: sqlite3.Connection | None = None,
) -> ColumnIdentifyResult:
    """识别并锚定所有列角色。

    Args:
        sheet: openpyxl Worksheet 对象。
        header_row: 表头行号（来自 SheetIdentifyResult.header_row）。
        conn: 可选 SQLite 连接，提供时读写 app_meta 缓存。

    Returns:
        ColumnIdentifyResult，含匹配列、待确认列、缺失必需列。

    Raises:
        MissingRequiredColumnsError: 缺少任一必需锚定列时抛出。
    """
    file_key = getattr(sheet, "title", "unknown")
    header_values = _row_values(sheet, header_row)

    if conn is not None:
        _ensure_app_meta_table(conn)

    candidates = _load_overrides_or_anchor(sheet, header_row, header_values, file_key, conn)
    final_matches, needs_confirm = _build_best_matches(candidates)
    _check_missing_required(final_matches, needs_confirm)

    return ColumnIdentifyResult(
        matches=tuple(final_matches),
        needs_confirm=tuple(needs_confirm),
        missing_required=(),
    )


def save_column_override(
    conn: sqlite3.Connection,
    file_key: str,
    role: ColumnRole,
    col_index: int,
) -> None:
    """将用户手动选列结果缓存到 app_meta。

    Args:
        conn: SQLite 连接。
        file_key: 文件标识键（建议用文件名 hash）。
        role: 列角色。
        col_index: 列索引（0-based）。
    """
    _ensure_app_meta_table(conn)
    key = f"col_override:{file_key}:{role.value}"
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
            (key, str(col_index)),
        )
    _LOGGER.info("缓存列覆盖：%s → %d", key, col_index)


def load_column_overrides(
    conn: sqlite3.Connection,
    file_key: str,
) -> dict[ColumnRole, int]:
    """读取缓存的手动列映射。

    Args:
        conn: SQLite 连接。
        file_key: 文件标识键。

    Returns:
        角色 → 列索引的映射字典，无缓存时返回空字典。
    """
    _ensure_app_meta_table(conn)
    prefix = f"col_override:{file_key}:"
    rows = conn.execute(
        "SELECT key, value FROM app_meta WHERE key LIKE ?",
        (prefix + "%",),
    ).fetchall()
    result: dict[ColumnRole, int] = {}
    for key, value in rows:
        role_value = key[len(prefix):]
        try:
            result[ColumnRole(role_value)] = int(value)
        except (ValueError, KeyError):
            _LOGGER.warning("忽略无效缓存条目：%s=%s", key, value)
    return result


# ── identify_columns 子函数 ───────────────────────────────────────────────


def _load_overrides_or_anchor(
    sheet: Any,
    header_row: int,
    header_values: tuple[object, ...],
    file_key: str,
    conn: sqlite3.Connection | None,
) -> list[ColumnMatch]:
    """有缓存时返回缓存候选，否则执行锚定+指纹识别。

    Args:
        sheet: openpyxl Worksheet。
        header_row: 表头行号。
        header_values: 表头行单元格值。
        file_key: 文件标识键。
        conn: 可选 SQLite 连接。

    Returns:
        候选 ColumnMatch 列表。
    """
    if conn is not None:
        overrides = load_column_overrides(conn, file_key)
        if overrides:
            _LOGGER.info("使用缓存列映射，共 %d 列", len(overrides))
            return [
                ColumnMatch(
                    role=role,
                    col_index=idx,
                    header_text=_cell_str(header_values[idx]) if idx < len(header_values) else "",
                    confidence=1.0,
                )
                for role, idx in overrides.items()
            ]
    return _anchor_and_fingerprint(sheet, header_row, header_values)


def _anchor_and_fingerprint(
    sheet: Any,
    header_row: int,
    header_values: tuple[object, ...],
) -> list[ColumnMatch]:
    """精确锚定 + 辅助列匹配 + 指纹识别。

    Args:
        sheet: openpyxl Worksheet。
        header_row: 表头行号。
        header_values: 表头行单元格值。

    Returns:
        候选 ColumnMatch 列表。
    """
    candidates: list[ColumnMatch] = []
    for col_idx, raw in enumerate(header_values):
        text = _normalize(raw)
        if text in _ANCHOR_MAP:
            candidates.append(ColumnMatch(role=_ANCHOR_MAP[text], col_index=col_idx, header_text=text, confidence=1.0))
        elif any(kw in text for kw in _AUX_KEYWORDS):
            candidates.append(ColumnMatch(role=ColumnRole.NAME_AUX, col_index=col_idx, header_text=text, confidence=0.9))

    anchored = {m.col_index for m in candidates}
    data_rows = _sample_data_rows(sheet, header_row + 1, _FINGERPRINT_SAMPLE_ROWS)
    for col_idx in range(len(header_values)):
        if col_idx in anchored:
            continue
        col_data = [_cell_str(row[col_idx]) if col_idx < len(row) else "" for row in data_rows]
        match = fingerprint_column(col_idx, _cell_str(header_values[col_idx]), col_data)
        if match is not None:
            candidates.append(match)
    return candidates


def _build_best_matches(
    candidates: list[ColumnMatch],
) -> tuple[list[ColumnMatch], list[ColumnMatch]]:
    """每角色取置信度最高者，低于阈值归入 needs_confirm。

    Args:
        candidates: 所有候选匹配。

    Returns:
        (final_matches, needs_confirm) 两个列表。
    """
    best: dict[ColumnRole, ColumnMatch] = {}
    for m in candidates:
        if m.role not in best or m.confidence > best[m.role].confidence:
            best[m.role] = m

    final_matches: list[ColumnMatch] = []
    needs_confirm: list[ColumnMatch] = []
    for m in best.values():
        if m.confidence < CONFIDENCE_THRESHOLD:
            needs_confirm.append(m)
            _LOGGER.warning(
                "列 '%s'（index=%d）置信度 %.2f < %.2f，需人工确认",
                m.header_text, m.col_index, m.confidence, CONFIDENCE_THRESHOLD,
            )
        else:
            final_matches.append(m)
    return final_matches, needs_confirm


def _check_missing_required(
    final_matches: list[ColumnMatch],
    needs_confirm: list[ColumnMatch],
) -> None:
    """检查必需列是否缺失，辅助列缺失仅 WARNING。

    Args:
        final_matches: 已确认匹配列表。
        needs_confirm: 待确认列表。

    Raises:
        MissingRequiredColumnsError: 缺少任一必需锚定列时抛出。
    """
    matched_roles = {m.role for m in final_matches} | {m.role for m in needs_confirm}
    if ColumnRole.NAME_AUX not in matched_roles:
        _LOGGER.warning("辅助列（姓名/名称/单位/账户名/户名）未找到")
    missing = tuple(r for r in _REQUIRED_ROLES if r not in matched_roles)
    if missing:
        raise MissingRequiredColumnsError(missing)


# ── 内部辅助 ──────────────────────────────────────────────────────────────


def _ensure_app_meta_table(conn: sqlite3.Connection) -> None:
    """确保 app_meta 表存在。"""
    conn.execute("CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.commit()


def _normalize(value: object) -> str:
    """strip + NFKC 归一化 + 移除内部换行/多余空白。"""
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value).strip()
    # 移除内部换行和多余空白（如 "对方\n姓名" → "对方姓名"）
    text = "".join(text.split())
    return text


def _cell_str(value: object) -> str:
    """将单元格值转为字符串，None → 空串。"""
    if value is None:
        return ""
    return str(value).strip()


def _row_values(sheet: Any, row_index: int) -> tuple[object, ...]:
    """读取指定行的所有单元格值。"""
    rows = sheet.iter_rows(min_row=row_index, max_row=row_index, values_only=True)
    return tuple(next(rows, ()))


def _sample_data_rows(sheet: Any, start_row: int, n: int) -> list[tuple[object, ...]]:
    """采样数据行（最多 n 行）。"""
    result: list[tuple[object, ...]] = []
    for row in sheet.iter_rows(min_row=start_row, max_row=start_row + n - 1, values_only=True):
        result.append(tuple(row))
    return result

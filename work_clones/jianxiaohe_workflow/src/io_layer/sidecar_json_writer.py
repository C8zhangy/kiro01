"""src/io_layer/sidecar_json_writer.py — JSON trace 边车写入"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from src.bootstrap.atomic_writer import AtomicWriter
from src.bootstrap.logging_center import get_logger

_LOGGER = get_logger(__name__)
_TRACE_LEVELS = {"summary", "full"}


@dataclass(frozen=True)
class JsonTraceRow:
    """单行 JSON trace 记录。"""

    row_index: int
    level: str
    label: str | None
    confidence: int
    topk_ids: tuple[str, ...]
    main_score: float
    trace_text: str
    detail: dict[str, Any] | None


@dataclass(frozen=True)
class JsonWriteResult:
    """JSON trace 写入结果。"""

    output_path: Path
    total_rows: int
    detail_rows: int


def write_sidecar_json(
    source_path: Path,
    rows: Sequence[JsonTraceRow],
    trace_level: str,
    output_dir: Path,
) -> JsonWriteResult:
    """
    将决策 trace 写入边车 JSON 文件。

    Args:
        source_path: 原始 xlsx 路径（用于生成输出文件名）。
        rows: 全部行的 trace 数据。
        trace_level: "summary" | "full"。
        output_dir: 输出目录（03 打标分类/）。

    Returns:
        JsonWriteResult。

    Raises:
        ValueError: trace_level 非法。
        OSError: 磁盘写入失败。
    """
    _validate_trace_level(trace_level)
    now = datetime.now().astimezone()
    serialized_rows = [_serialize_row(row, trace_level) for row in rows]
    detail_rows = sum(1 for row in serialized_rows if row["detail"] is not None)
    output_path = output_dir / _format_output_filename(source_path, now)
    payload = {
        "source_file": source_path.name,
        "generated_at": now.isoformat(timespec="seconds"),
        "trace_level": trace_level,
        "total_rows": len(rows),
        "rows": serialized_rows,
    }
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    with AtomicWriter(output_path) as f:
        f.write(raw)

    _LOGGER.info(
        "JSON trace写入完成：%s，总行数%d，详细trace行数%d",
        output_path,
        len(rows),
        detail_rows,
    )
    return JsonWriteResult(
        output_path=output_path,
        total_rows=len(rows),
        detail_rows=detail_rows,
    )


def _build_output_filename(source_path: Path) -> str:
    """生成 [YYYYMMDD_HHMMSS]原文件名.监小盒.json。"""
    return _format_output_filename(source_path, datetime.now().astimezone())


def _should_include_detail(confidence: int, trace_level: str) -> bool:
    """判断是否输出详细 trace。summary 模式仅 confidence < 85 输出。"""
    _validate_trace_level(trace_level)
    if trace_level == "full":
        return True
    return confidence < 85


def _validate_trace_level(trace_level: str) -> None:
    if trace_level not in _TRACE_LEVELS:
        raise ValueError(f"非法 trace_level：{trace_level}")


def _serialize_row(row: JsonTraceRow, trace_level: str) -> dict[str, Any]:
    detail = row.detail if _should_include_detail(row.confidence, trace_level) else None
    return {
        "row_index": row.row_index,
        "level": row.level,
        "label": row.label,
        "confidence": row.confidence,
        "topk_ids": list(row.topk_ids),
        "main_score": row.main_score,
        "trace_text": row.trace_text,
        "detail": detail,
    }


def _format_output_filename(source_path: Path, timestamp: datetime) -> str:
    ts = timestamp.strftime("%Y%m%d_%H%M%S")
    return f"[{ts}]{source_path.stem}.监小盒.json"

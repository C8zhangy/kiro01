"""全流程 Pipeline 串联：分类打标 + 样本入库。"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Generator

from src.decision.trace_builder import DecisionTrace, build_trace
from src.retrieve.topk_voter import VoteResult, vote_topk
from src.decision._pipeline_helpers import (
    is_cold_start as _is_cold_start,
    build_freetext_cache_key as _build_freetext_cache_key,
    build_feature as _build_feature,
    retrieve_and_fuse as _retrieve_and_fuse,
    build_sample_row_from_raw,
)
from src.decision._task_history_helpers import (
    resolve_task_history_id,
    write_decision_log,
    finish_classify_task,
    create_intake_task,
    finish_intake_task,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RowDecision:
    """单行决策结果。"""

    row_index: int
    label: str          # 空串表示留空
    confidence: int     # 0-99
    is_blank: bool
    info: str
    trace: DecisionTrace


@dataclass(frozen=True)
class ClassifySummary:
    """分类打标总结。"""

    total_rows: int
    labeled_count: int
    blank_count: int
    confidence_distribution: dict[str, int]   # {"high": n, "medium": n, "low": n}
    label_distribution: dict[str, int]        # {label: count}


def _write_summary_log(summary: ClassifySummary, task_id: str) -> None:
    """输出分类打标总结日志：基本信息+置信度分布+标签分布。

    Args:
        summary: 分类总结数据。
        task_id: 任务 ID。
    """
    dist = summary.confidence_distribution
    logger.info(
        "分类打标总结 task_id=%s | total=%d labeled=%d blank=%d"
        " | 置信度: high=%d medium=%d low=%d | 标签分布: %s",
        task_id, summary.total_rows, summary.labeled_count, summary.blank_count,
        dist.get("high", 0), dist.get("medium", 0), dist.get("low", 0),
        summary.label_distribution,
    )


def _make_blank_decision(idx: int) -> RowDecision:
    """构造留空决策结果。

    Args:
        idx: 行索引。

    Returns:
        is_blank=True 的 RowDecision。
    """
    vr = VoteResult(label=None, confidence=0, is_blank=True, winning_source=None, vote_counts={})
    trace = build_trace(idx, vr, [])
    return RowDecision(row_index=idx, label="", confidence=0, is_blank=True, info="", trace=trace)


def _process_classify_row(
    conn: sqlite3.Connection,
    idx: int,
    row: dict,
    col_map: dict,
    subject_kind: str,
    account_no: str,
    cache: dict,
    bm25_retriever,
    entity_retriever,
    periodic_retriever,
) -> RowDecision:
    """处理单行分类决策（非冷启动、非空freetext路径）。"""
    from src.decision.info_extractor import extract_info

    feature = _build_feature(row, col_map, subject_kind, account_no)
    cache_key = _build_freetext_cache_key(feature)
    if cache_key in cache:
        candidates = cache[cache_key]
    else:
        _, candidates = _retrieve_and_fuse(
            conn, feature, subject_kind, account_no,
            bm25_retriever, entity_retriever, periodic_retriever,
        )
        cache[cache_key] = candidates

    # vote_topk 内部已调用 confidence_policy.compute_confidence
    vote_result = vote_topk(candidates)
    cp_name = row.get(col_map.get("counterparty_name", "")) if col_map.get("counterparty_name") else None
    info = extract_info(
        candidates[0] if candidates else None,
        cp_name, feature.freetext_concat, feature.entity_hits,
    ) or ""
    trace = build_trace(idx, vote_result, candidates)
    return RowDecision(
        row_index=idx, label=vote_result.label or "", confidence=vote_result.confidence,
        is_blank=vote_result.is_blank, info=info, trace=trace,
    )


def _update_classify_stats(
    decision: RowDecision,
    labeled_count: int,
    blank_count: int,
    conf_dist: dict,
    label_dist: dict,
) -> tuple[int, int]:
    """更新分类统计计数器，返回 (labeled_count, blank_count)。"""
    if decision.is_blank:
        blank_count += 1
    else:
        labeled_count += 1
        label_dist[decision.label] = label_dist.get(decision.label, 0) + 1
    c = decision.confidence
    if c >= 71:
        conf_dist["high"] += 1
    elif c >= 40:
        conf_dist["medium"] += 1
    else:
        conf_dist["low"] += 1
    return labeled_count, blank_count


def _init_classify_state(
    conn: sqlite3.Connection, task_id: str, cold: bool,
) -> tuple[int, int, int, dict, dict]:
    """初始化分类Pipeline状态，返回 (th_id, labeled, blank, conf_dist, label_dist)。"""
    if cold:
        logger.info("冷启动模式：samples 表为空，全部留空 task_id=%s", task_id)
    th_id = resolve_task_history_id(conn, task_id)
    return th_id, 0, 0, {"high": 0, "medium": 0, "low": 0}, {}


def run_classify_pipeline(
    conn: sqlite3.Connection,
    rows: list[dict],
    col_map: dict,
    subject_kind: str,
    account_no: str,
    task_id: str,
    *,
    bm25_retriever=None,
    entity_retriever=None,
    periodic_retriever=None,
) -> Generator[RowDecision, None, ClassifySummary]:
    """分类打标全流程 Pipeline。逐行 yield RowDecision，return ClassifySummary。

    冷启动(0样本)全部留空；空freetext直接留空；同freetext指纹缓存复用。
    """
    cold = _is_cold_start(conn)
    th_id, labeled_count, blank_count, conf_dist, label_dist = _init_classify_state(
        conn, task_id, cold,
    )
    cache: dict[str, list] = {}

    # 诊断：写出 col_map、rows 和每行 freetext
    import os as _os
    _diag_dir = _os.path.dirname(_os.path.abspath(conn.execute("PRAGMA database_list").fetchone()[2]))
    _diag_file = _os.path.join(_diag_dir, "03 打标分类", "_diag_freetext.txt")
    _diag_lines = [f"cold={cold}", f"col_map={col_map}", f"subject_kind={subject_kind}", ""]
    for _i, _r in enumerate(rows):
        _diag_lines.append(f"row[{_i}]={_r}")

    for idx, row in enumerate(rows):
        feature = _build_feature(row, col_map, subject_kind, account_no)
        _diag_lines.append(f"feature[{idx}].freetext_concat='{feature.freetext_concat}'")
        if not feature.freetext_concat.strip() or cold:
            decision = _make_blank_decision(idx)
        else:
            decision = _process_classify_row(
                conn, idx, row, col_map, subject_kind, account_no,
                cache, bm25_retriever, entity_retriever, periodic_retriever,
            )

        labeled_count, blank_count = _update_classify_stats(
            decision, labeled_count, blank_count, conf_dist, label_dist,
        )
        write_decision_log(conn, th_id, idx, decision)
        yield decision

    # 写出诊断文件
    try:
        with open(_diag_file, "w", encoding="utf-8") as _f:
            _f.write("\n".join(_diag_lines))
    except Exception:
        pass

    summary = ClassifySummary(
        total_rows=len(rows),
        labeled_count=labeled_count,
        blank_count=blank_count,
        confidence_distribution=conf_dist,
        label_distribution=label_dist,
    )
    _write_summary_log(summary, task_id)
    finish_classify_task(conn, th_id, "SUCCESS", len(rows), labeled_count, blank_count)
    return summary


def _build_sample_rows(
    rows: list[dict],
    col_map: dict,
    subject_kind: str,
    account_no: str,
    source_file: str,
) -> list:
    """将原始行列表转换为 SampleRow 列表。"""
    return [
        build_sample_row_from_raw(idx, row, col_map, subject_kind, account_no, source_file)
        for idx, row in enumerate(rows)
    ]


def run_intake_pipeline(
    conn: sqlite3.Connection,
    rows: list[dict],
    col_map: dict,
    subject_kind: str,
    account_no: str,
    task_id: str,
    source_file: str,
    *,
    bm25_retriever=None,
    entity_extractor=None,
) -> "IntakeResult":
    """样本入库全流程：特征→去重→入库→索引rebuild→task_history记录。"""
    from src.dedup.dedup_engine import ingest_samples

    th_id = create_intake_task(conn, source_file)
    conn.commit()

    sample_rows = _build_sample_rows(rows, col_map, subject_kind, account_no, source_file)
    result = ingest_samples(
        conn, sample_rows, source_file=source_file, task_type="intake",
        bm25_retriever=bm25_retriever, entity_extractor=entity_extractor,
    )

    if bm25_retriever is not None:
        try:
            bm25_retriever.rebuild_index(conn)
            logger.info("BM25 索引 rebuild 完成 source_file=%s", source_file)
        except Exception:
            logger.exception("BM25 rebuild_index 失败")
            raise

    # entity_retriever 直接查询 samples 表，无独立索引，入库后自动生效，无需 rebuild。
    # periodic_retriever 无独立缓存索引，无需 rebuild。

    finish_intake_task(conn, th_id, "SUCCESS", len(rows), result.inserted, result.overwritten)
    conn.commit()
    logger.info(
        "run_intake_pipeline 完成 task_id=%s th_id=%d inserted=%d overwritten=%d skipped=%d",
        task_id, th_id, result.inserted, result.overwritten, result.skipped_conflict,
    )
    return result

"""tests/test_topk_vote.py — 3.4-topk-vote 验收测试"""
from __future__ import annotations

import pytest

from src.retrieve.topk_voter import CandidateSample, VoteResult, vote_topk
from src.decision.info_extractor import extract_info
from src.decision.confidence_policy import compute_confidence
from src.decision.trace_builder import build_trace, DecisionTrace


# ─── 辅助工厂 ────────────────────────────────────────────────────────────────

def _make(
    sid: str,
    score: float,
    label: str | None,
    source: str = "auto",
    info: str | None = None,
    cp: str | None = None,
) -> CandidateSample:
    return CandidateSample(
        sample_id=sid,
        rrf_score=score,
        label_type=label,
        label_info=info,
        label_source=source,
        counterparty_name=cp,
        freetext_concat="",
    )


# ─── vote_topk 测试 ───────────────────────────────────────────────────────────

def test_empty_candidates_blank():
    result = vote_topk([], k=7)
    assert result.is_blank is True
    assert result.confidence == 0
    assert result.label is None


def test_two_candidates_blank():
    cands = [_make(f"s{i}", 0.1, "工资") for i in range(2)]
    result = vote_topk(cands, k=7)
    assert result.is_blank is True
    assert result.confidence <= 39


def test_five_consistent_high_confidence():
    cands = [_make(f"s{i}", 0.1, "工资") for i in range(5)]
    result = vote_topk(cands, k=7)
    assert result.is_blank is False
    assert result.confidence >= 71


def test_human_priority_over_auto():
    """4 human '工资' + 3 auto '转账' → human 优先，返回'工资'"""
    cands = (
        [_make(f"h{i}", 0.1, "工资", source="human") for i in range(4)]
        + [_make(f"a{i}", 0.09, "转账", source="auto") for i in range(3)]
    )
    result = vote_topk(cands, k=7)
    assert result.label == "工资"
    assert result.winning_source == "human"


def test_no_conflict_high_confidence():
    """2 human + 5 auto 同标签 → 不冲突，confidence 高"""
    cands = (
        [_make(f"h{i}", 0.1, "工资", source="human") for i in range(2)]
        + [_make(f"a{i}", 0.09, "工资", source="auto") for i in range(5)]
    )
    result = vote_topk(cands, k=7)
    assert result.is_blank is False
    assert result.confidence >= 71


def test_top1_rrf_below_threshold_blank():
    cands = [_make(f"s{i}", 0.005, "工资") for i in range(7)]
    result = vote_topk(cands, k=7, min_rrf_score=0.01)
    assert result.is_blank is True
    assert result.label is None


def test_three_way_tie_blank():
    """3:3:1 三方并列 → 留空, confidence 40-55"""
    cands = (
        [_make(f"a{i}", 0.1, "工资") for i in range(3)]
        + [_make(f"b{i}", 0.09, "转账") for i in range(3)]
        + [_make("c0", 0.08, "其他")]
    )
    result = vote_topk(cands, k=7)
    assert result.is_blank is True
    assert 40 <= result.confidence <= 55


def test_small_sample_cap():
    """候选 3-6 → confidence 封顶 75"""
    cands = [_make(f"s{i}", 0.1, "工资") for i in range(5)]
    result = vote_topk(cands, k=7)
    assert result.confidence <= 75


def test_default_k_fallback():
    """settings.toml 缺少 topk 时使用默认值 7（函数签名默认值）"""
    cands = [_make(f"s{i}", 0.1, "工资") for i in range(7)]
    # 不传 k，使用默认值 7
    result = vote_topk(cands)
    assert result is not None


# ─── extract_info 测试 ────────────────────────────────────────────────────────

def test_extract_info_no_neighbor():
    assert extract_info(None, "张三", "转账给张三", []) is None


def test_extract_info_neighbor_info_none():
    neighbor = _make("n1", 0.1, "工资", info=None)
    assert extract_info(neighbor, "张三", "转账", []) is None


def test_extract_info_does_not_copy_neighbor():
    """邻居 label_info='张三' → 不返回'张三'，返回当前行 counterparty_name"""
    neighbor = _make("n1", 0.1, "工资", info="张三", cp="李四")
    result = extract_info(neighbor, "王五", "转账给王五", [])
    assert result == "王五"
    assert result != "张三"


def test_extract_info_fallback2_entity():
    neighbor = _make("n1", 0.1, "工资", info="某公司")
    result = extract_info(neighbor, None, "转账给某公司", ["某公司"])
    assert result == "某公司"


def test_extract_info_fallback3_freetext():
    neighbor = _make("n1", 0.1, "工资", info="某公司")
    result = extract_info(neighbor, None, "转账给张三工资", [])
    assert result is not None
    assert result != "某公司"


def test_extract_info_all_empty_returns_none():
    neighbor = _make("n1", 0.1, "工资", info="某公司")
    result = extract_info(neighbor, None, "123456", [])
    assert result is None


# ─── compute_confidence 测试 ──────────────────────────────────────────────────

def test_confidence_range():
    conf, _ = compute_confidence(
        total_candidates=7,
        vote_counts={"工资": 5, "转账": 2},
        k=7,
        top1_rrf=0.05,
        min_rrf_score=0.01,
        has_human_auto_conflict=False,
        human_count=5,
        auto_count=0,
    )
    assert 0 <= conf <= 99


def test_confidence_high_agreement():
    conf, is_blank = compute_confidence(
        total_candidates=7,
        vote_counts={"工资": 6, "转账": 1},
        k=7,
        top1_rrf=0.05,
        min_rrf_score=0.01,
        has_human_auto_conflict=False,
        human_count=6,
        auto_count=0,
    )
    assert conf >= 71
    assert is_blank is False


def test_confidence_conflict_penalty():
    """human 票少时降 10 分"""
    conf_no_conflict, _ = compute_confidence(
        total_candidates=7,
        vote_counts={"工资": 5},
        k=7,
        top1_rrf=0.05,
        min_rrf_score=0.01,
        has_human_auto_conflict=False,
        human_count=5,
        auto_count=0,
    )
    conf_conflict, _ = compute_confidence(
        total_candidates=7,
        vote_counts={"工资": 5},
        k=7,
        top1_rrf=0.05,
        min_rrf_score=0.01,
        has_human_auto_conflict=True,
        human_count=2,
        auto_count=3,
    )
    assert conf_conflict == conf_no_conflict - 10


# ─── build_trace 测试 ─────────────────────────────────────────────────────────

def test_build_trace_structure():
    cands = [_make(f"s{i}", 0.1, "工资") for i in range(5)]
    vote = vote_topk(cands, k=7)
    trace = build_trace(0, vote, cands)
    assert isinstance(trace, DecisionTrace)
    assert trace.row_index == 0
    assert trace.level in ("high", "medium", "low", "blank")
    assert 0 <= trace.confidence <= 99
    assert len(trace.topk_ids) == 5


def test_build_trace_blank_level():
    vote = vote_topk([], k=7)
    trace = build_trace(3, vote, [])
    assert trace.level == "blank"
    assert trace.label is None
    assert trace.topk_ids == ()


def test_build_trace_high_level():
    cands = [_make(f"s{i}", 0.1, "工资") for i in range(7)]
    vote = vote_topk(cands, k=7)
    trace = build_trace(1, vote, cands)
    assert trace.level == "high"
    assert trace.confidence >= 71
    assert len(trace.topk_ids) == 7

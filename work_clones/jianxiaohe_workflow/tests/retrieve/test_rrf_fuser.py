"""tests/retrieve/test_rrf_fuser.py — RRF 融合模块测试"""
import pytest
from src.retrieve.rrf_fuser import RetrievalHit, RRFResult, fuse_rrf, K


def _hits(ids: list[str]) -> list[RetrievalHit]:
    return [RetrievalHit(sample_id=sid, score=float(len(ids) - i)) for i, sid in enumerate(ids)]


# 1. 三路各10条无交集 → 输出30条，每条分数为1/(K+rank_i)（单通道贡献）
def test_no_overlap_30_candidates():
    ch = {
        "bm25": _hits([f"a{i}" for i in range(10)]),
        "entity": _hits([f"b{i}" for i in range(10)]),
        "periodic": _hits([f"c{i}" for i in range(10)]),
    }
    result = fuse_rrf(ch)
    assert len(result.candidates) == 30
    # 每条 sample 只出现在一个通道，分数 = 1/(K + rank)，rank 1~10
    scores = {h.sample_id: h.score for h in result.candidates}
    for channel_prefix, hits in [("a", ch["bm25"]), ("b", ch["entity"]), ("c", ch["periodic"])]:
        for rank_0, hit in enumerate(hits):
            expected = 1.0 / (K + rank_0 + 1)
            assert abs(scores[hit.sample_id] - expected) < 1e-9


# 2. 三路完全相同 sample_id → 分数为三倍单路分
def test_full_overlap_triple_score():
    ids = [f"x{i}" for i in range(10)]
    ch = {"bm25": _hits(ids), "entity": _hits(ids), "periodic": _hits(ids)}
    result = fuse_rrf(ch)
    assert len(result.candidates) == 10
    expected_top = 3.0 / (K + 1)
    assert abs(result.candidates[0].score - expected_top) < 1e-9


# 3. 某一路为空 → 融合结果仅含其余两路
def test_one_empty_channel():
    ch = {
        "bm25": _hits([f"a{i}" for i in range(5)]),
        "entity": [],
        "periodic": _hits([f"c{i}" for i in range(5)]),
    }
    result = fuse_rrf(ch)
    assert len(result.candidates) == 10
    assert len(result.traces) == 2
    assert all(t.channel != "entity" for t in result.traces)


# 4. 三路全空 → 返回空 RRFResult
def test_all_empty():
    result = fuse_rrf({"bm25": [], "entity": [], "periodic": []})
    assert result.candidates == []
    assert result.traces == []


# 5. 两路含同一 sample 但 rank 不同 → 验证累加正确性
def test_partial_overlap_accumulation():
    ch = {
        "bm25": _hits(["shared", "a1", "a2"]),   # shared rank=1
        "entity": _hits(["b1", "shared", "b2"]),  # shared rank=2
    }
    result = fuse_rrf(ch)
    shared_score = 1.0 / (K + 1) + 1.0 / (K + 2)
    hit = next(h for h in result.candidates if h.sample_id == "shared")
    assert abs(hit.score - shared_score) < 1e-9


# 6. Top-30 截断：总候选 >30 时只返回前 30
def test_top30_truncation():
    ch = {
        "bm25": _hits([f"a{i}" for i in range(20)]),
        "entity": _hits([f"b{i}" for i in range(20)]),
    }
    result = fuse_rrf(ch)
    assert len(result.candidates) == 30
    # 验证降序
    scores = [h.score for h in result.candidates]
    assert scores == sorted(scores, reverse=True)


# 7. trace 中 top1_rank 反映融合后全局排名
def test_trace_top1_rank():
    # bm25 top1="a0"，entity top1="b0"，两者分数相同（均1/(K+1)），无交集
    ch = {
        "bm25": _hits(["a0", "a1"]),
        "entity": _hits(["b0", "b1"]),
    }
    result = fuse_rrf(ch)
    bm25_trace = next(t for t in result.traces if t.channel == "bm25")
    entity_trace = next(t for t in result.traces if t.channel == "entity")
    # 两个 top1 分数相同，全局 rank 应为 1 或 2
    assert bm25_trace.top1_rank in (1, 2)
    assert entity_trace.top1_rank in (1, 2)


# 8. neighbor_sample_ids 不足3条时按实际长度返回
def test_neighbor_ids_less_than_3():
    ch = {"bm25": _hits(["x0", "x1"]), "entity": [], "periodic": []}
    result = fuse_rrf(ch)
    assert len(result.traces) == 1
    assert result.traces[0].neighbor_sample_ids == ("x0", "x1")


# 9. neighbor_sample_ids 取通道原始前3个 sample_id
def test_neighbor_ids_top3():
    ids = [f"n{i}" for i in range(10)]
    ch = {"bm25": _hits(ids)}
    result = fuse_rrf(ch)
    assert result.traces[0].neighbor_sample_ids == ("n0", "n1", "n2")


# 10. 模块可独立 import 无副作用（import 本身即验证）
def test_import_no_side_effect():
    import importlib
    import src.retrieve.rrf_fuser as m
    assert hasattr(m, "fuse_rrf")
    assert m.K == 60

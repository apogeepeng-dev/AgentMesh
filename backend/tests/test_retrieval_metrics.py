"""检索指标单测。

指标算错会污染所有结论，因此这里全部用**手算值**断言，而不是"跑通即可"。
"""

from __future__ import annotations

import pytest

from app.evaluator.retrieval_cases import (
    CorpusDoc,
    RetrievalCase,
    validate_dataset,
)
from app.evaluator.retrieval_metrics import (
    ChunkRelevance,
    compute_retrieval_metrics,
    ndcg_at_k,
    random_recall_baseline,
    score_query,
)

# 手算基准：DCG(1/log2(3)) 与 IDCG(1/log2(2) + 1/log2(3))
_DCG_RANK2 = 0.6309297535714574
_IDCG_TWO = 1.6309297535714574


def _chunk(chunk_id: str, *quotes: str) -> ChunkRelevance:
    return ChunkRelevance(chunk_id=chunk_id, covered_quotes=frozenset(quotes))


def test_perfect_ranking_scores_one() -> None:
    retrieved = [_chunk("c1", "q1"), _chunk("c2", "q2"), _chunk("c3")]
    score = score_query(retrieved, {"q1", "q2"}, k=3)

    assert score.recall == 1.0
    assert score.reciprocal_rank == 1.0
    assert score.ndcg == pytest.approx(1.0)
    assert score.hit is True


def test_partial_hit_matches_hand_computation() -> None:
    # 排名：[不相关, 覆盖 q2, 不相关]；标注 {q1, q2}
    retrieved = [_chunk("c1"), _chunk("c2", "q2"), _chunk("c3")]
    score = score_query(retrieved, {"q1", "q2"}, k=3)

    assert score.recall == pytest.approx(0.5)
    assert score.reciprocal_rank == pytest.approx(0.5)
    assert score.ndcg == pytest.approx(_DCG_RANK2 / _IDCG_TWO)
    assert score.hit is True


def test_zero_hit_scores_zero() -> None:
    score = score_query([_chunk("c1"), _chunk("c2")], {"q1"}, k=5)

    assert score.recall == 0.0
    assert score.reciprocal_rank == 0.0
    assert score.ndcg == 0.0
    assert score.hit is False


def test_k_truncation_is_respected() -> None:
    """相关结果排在 k 之外时必须判未命中——这是 k 的语义边界。"""
    retrieved = [_chunk("c1"), _chunk("c2"), _chunk("c3", "q1")]

    assert score_query(retrieved, {"q1"}, k=2).recall == 0.0
    assert score_query(retrieved, {"q1"}, k=2).hit is False
    # 放宽 k 后命中，证明差异只来自截断
    assert score_query(retrieved, {"q1"}, k=3).recall == 1.0


def test_one_chunk_covering_multiple_quotes_counts_each() -> None:
    """Recall 以 quote 计数：一个 chunk 覆盖两个 quote 应贡献两次命中。"""
    score = score_query([_chunk("c1", "q1", "q2")], {"q1", "q2", "q3"}, k=3)

    assert score.recall == pytest.approx(2 / 3)


def test_same_quote_covered_by_two_chunks_counts_once() -> None:
    """集合语义：同一个 quote 被多个 chunk 覆盖只算一次。"""
    score = score_query([_chunk("c1", "q1"), _chunk("c2", "q1")], {"q1"}, k=3)

    assert score.recall == 1.0
    assert score.reciprocal_rank == 1.0


def test_empty_relevant_quotes_raises() -> None:
    with pytest.raises(ValueError):
        score_query([_chunk("c1")], set(), k=3)


def test_ndcg_ideal_uses_min_of_relevant_total_and_k() -> None:
    # 相关条目上界 5，但 k=2 → IDCG 只累加前 2 位，完美前两名即为 1.0
    assert ndcg_at_k([True, True], relevant_total=5, k=2) == pytest.approx(1.0)
    assert ndcg_at_k([], relevant_total=5, k=2) == 0.0
    assert ndcg_at_k([True], relevant_total=0, k=2) == 0.0


def test_aggregate_metrics_are_macro_average() -> None:
    scores = [
        score_query([_chunk("c1", "q1")], {"q1"}, k=1),
        score_query([_chunk("c2")], {"q1"}, k=1),
    ]
    metrics = compute_retrieval_metrics(scores, k=1)

    assert metrics.k == 1
    assert metrics.total_queries == 2
    assert metrics.recall_at_k == pytest.approx(0.5)
    assert metrics.mrr == pytest.approx(0.5)
    assert metrics.ndcg_at_k == pytest.approx(0.5)
    assert metrics.hit_rate == pytest.approx(0.5)


def test_aggregate_empty_returns_zeros() -> None:
    metrics = compute_retrieval_metrics([], k=5)

    assert metrics.total_queries == 0
    assert metrics.recall_at_k == 0.0


def test_random_baseline_matches_k_over_n_for_single_relevant() -> None:
    """单相关块时随机基线约等于 k/N——用来暴露"语料太小、指标虚高"。"""
    assert random_recall_baseline(5, 8) == pytest.approx(0.625)
    assert random_recall_baseline(5, 16) == pytest.approx(0.3125)
    assert random_recall_baseline(1, 8) == pytest.approx(0.125)


def test_random_baseline_edge_cases() -> None:
    assert random_recall_baseline(5, 0) == 0.0
    assert random_recall_baseline(5, 5) == 1.0  # k 覆盖全部语料
    assert random_recall_baseline(5, 8, relevant_chunks=0) == 0.0


def test_validate_accepts_well_formed_dataset() -> None:
    """自洽的数据集必须零问题（校验的是传入的那一份，没有内置默认值）。"""
    corpus = [
        CorpusDoc(id="d1", title="t", text="供应商须提交营业执照与 PPAP 文件包。"),
    ]
    cases = [
        RetrievalCase(
            id="c1",
            category="采购",
            query="要提交什么？",
            relevant_quotes=["营业执照与 PPAP 文件包"],
        )
    ]

    assert validate_dataset(corpus, cases) == []


def test_validation_detects_broken_labels() -> None:
    """校验必须作用于**传入的**数据集，否则就是假安全。"""
    corpus = [CorpusDoc(id="d1", title="t", text="正文内容")]
    cases = [
        RetrievalCase(id="c1", category="x", query="q1", relevant_quotes=["不存在的标注"]),
        RetrievalCase(id="c2", category="x", query="q2", relevant_quotes=[]),
    ]

    problems = validate_dataset(corpus, cases)

    assert len(problems) == 2
    assert any("找不到" in p for p in problems)
    assert any("缺少标注" in p for p in problems)


def test_validation_detects_duplicate_ids() -> None:
    corpus = [
        CorpusDoc(id="d1", title="t", text="正文"),
        CorpusDoc(id="d1", title="t2", text="正文2"),
    ]
    cases = [
        RetrievalCase(id="c1", category="x", query="q", relevant_quotes=["正文"]),
        RetrievalCase(id="c1", category="x", query="q2", relevant_quotes=["正文2"]),
    ]

    problems = validate_dataset(corpus, cases)

    assert any("文档 id 重复" in p for p in problems)
    assert any("用例 id 重复" in p for p in problems)

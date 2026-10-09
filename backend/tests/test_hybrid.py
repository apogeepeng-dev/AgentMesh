"""混合检索与 RRF 融合测试。

消融实验的可信度建立在两件事上：
    1. **融合只按排名**（BM25 分数与余弦不可比，做分数加权会引入量纲问题）；
    2. **四条臂的接口一致**——`HybridRetriever` 必须能直接替换 `Retriever` 参与既有评测。
"""

from __future__ import annotations

import pytest

from app.rag.hybrid import HybridRetriever, reciprocal_rank_fusion
from app.rag.vector_store import Chunk, ScoredChunk


def _hit(chunk_id: str, score: float = 1.0) -> ScoredChunk:
    return ScoredChunk(
        chunk=Chunk(id=chunk_id, text=f"文本{chunk_id}", document_id="d1"), score=score
    )


def _ids(hits: list[ScoredChunk]) -> list[str]:
    return [hit.chunk.id for hit in hits]


# ------------------------------------------------------------------ RRF


def test_rrf_prefers_item_ranked_high_in_both_lists() -> None:
    dense = [_hit("a"), _hit("b"), _hit("c")]
    sparse = [_hit("b"), _hit("a"), _hit("d")]

    fused = reciprocal_rank_fusion([dense, sparse])

    assert set(_ids(fused)[:2]) == {"a", "b"}


def test_rrf_keeps_union_of_candidates() -> None:
    """只被一路召回的 chunk 也必须进入融合结果——否则混合检索就白做了。"""
    dense = [_hit("a")]
    sparse = [_hit("z")]

    fused = reciprocal_rank_fusion([dense, sparse])

    assert set(_ids(fused)) == {"a", "z"}


def test_rrf_deduplicates_same_chunk() -> None:
    fused = reciprocal_rank_fusion([[_hit("a")], [_hit("a")]])

    assert _ids(fused) == ["a"]


def test_rrf_accumulates_scores_across_lists() -> None:
    """同一 chunk 出现在两路时分数累加，因此应排在只出现在一路的前面。"""
    dense = [_hit("both"), _hit("dense_only")]
    sparse = [_hit("both"), _hit("sparse_only")]

    fused = reciprocal_rank_fusion([dense, sparse])

    assert fused[0].chunk.id == "both"


def test_rrf_respects_weights() -> None:
    dense = [_hit("a")]
    sparse = [_hit("b")]

    fused = reciprocal_rank_fusion([dense, sparse], weights=[1.0, 0.0])

    assert _ids(fused)[0] == "a"


def test_rrf_rejects_mismatched_weights() -> None:
    with pytest.raises(ValueError, match="weights"):
        reciprocal_rank_fusion([[_hit("a")]], weights=[1.0, 2.0])


def test_rrf_handles_empty_input() -> None:
    assert reciprocal_rank_fusion([]) == []
    assert reciprocal_rank_fusion([[], []]) == []


def test_rrf_orders_by_rank_not_by_raw_score() -> None:
    """关键性质：BM25 分数（几十）与余弦（0~1）量纲不同，融合必须只看排名。"""
    dense = [ScoredChunk(chunk=_hit("a").chunk, score=0.9)]
    sparse = [ScoredChunk(chunk=_hit("a").chunk, score=42.0)]

    fused = reciprocal_rank_fusion([dense, sparse])

    assert len(fused) == 1
    assert fused[0].score == pytest.approx(2 / 61, abs=1e-9)  # 1/(60+1) 各一次


# ------------------------------------------------------- HybridRetriever


class _StubDense:
    def __init__(self, mapping: dict[str, list[str]]) -> None:
        self._mapping = mapping
        self.calls: list[tuple[str, int]] = []

    async def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
        self.calls.append((query, top_k))
        return [_hit(cid) for cid in self._mapping.get(query, [])][:top_k]


class _StubSparse:
    def __init__(self, mapping: dict[str, list[str]]) -> None:
        self._mapping = mapping
        self.last_top_k: int | None = None

    def add_chunks(self, chunks: object) -> int:  # pragma: no cover - 仅接口占位
        return 0

    def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
        self.last_top_k = top_k
        return [_hit(cid) for cid in self._mapping.get(query, [])][:top_k]


class _StubReranker:
    def __init__(self) -> None:
        self.seen: list[str] = []

    async def rerank(
        self, query: str, candidates: list[ScoredChunk], top_k: int
    ) -> list[ScoredChunk]:
        self.seen = _ids(list(candidates))
        # 反转顺序，用于验证"重排确实改变了顺序"
        return list(reversed(list(candidates)))[:top_k]


async def test_dense_only_returns_dense_order() -> None:
    retriever = HybridRetriever(_StubDense({"q": ["a", "b", "c"]}))  # type: ignore[arg-type]

    assert _ids(await retriever.search("q", top_k=2)) == ["a", "b"]


async def test_hybrid_merges_sparse_candidates() -> None:
    dense = _StubDense({"q": ["a", "b"]})
    sparse = _StubSparse({"q": ["z"]})
    retriever = HybridRetriever(dense, sparse=sparse)  # type: ignore[arg-type]

    ids = _ids(await retriever.search("q", top_k=3))

    assert "z" in ids


async def test_rerank_pool_is_candidate_k_not_top_k() -> None:
    """有重排时必须多召回：只召回 top_k 的话重排无事可做。"""
    dense = _StubDense({"q": [f"c{i}" for i in range(30)]})
    retriever = HybridRetriever(dense, reranker=_StubReranker(), candidate_k=20)  # type: ignore[arg-type]

    await retriever.search("q", top_k=5)

    assert dense.calls[0][1] == 20


async def test_rerank_receives_fused_candidates_and_truncates() -> None:
    dense = _StubDense({"q": ["a", "b", "c"]})
    sparse = _StubSparse({"q": ["d"]})
    reranker = _StubReranker()
    retriever = HybridRetriever(
        dense, sparse=sparse, reranker=reranker, candidate_k=10  # type: ignore[arg-type]
    )

    result = await retriever.search("q", top_k=2)

    assert set(reranker.seen) == {"a", "b", "c", "d"}
    assert len(result) == 2


async def test_rerank_changes_order() -> None:
    dense = _StubDense({"q": ["a", "b", "c"]})
    retriever = HybridRetriever(dense, reranker=_StubReranker(), candidate_k=10)  # type: ignore[arg-type]

    assert _ids(await retriever.search("q", top_k=3)) == ["c", "b", "a"]


async def test_flags_expose_enabled_modules() -> None:
    """消融表要能自证每条臂到底开了什么，靠的就是这两个属性。"""
    plain = HybridRetriever(_StubDense({}))  # type: ignore[arg-type]
    both = HybridRetriever(  # type: ignore[arg-type]
        _StubDense({}), sparse=_StubSparse({}), reranker=_StubReranker()
    )

    assert (plain.uses_sparse, plain.uses_rerank) == (False, False)
    assert (both.uses_sparse, both.uses_rerank) == (True, True)


async def test_add_chunks_feeds_both_indexes() -> None:
    """同一份 chunk 必须同时进稠密与稀疏索引，否则两路检索看到的语料不一致。"""
    written: list[str] = []

    class _Dense:
        async def add_chunks(self, chunks: list[Chunk]) -> int:
            written.extend(chunk.id for chunk in chunks)
            return len(chunks)

        async def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
            return []

    class _Sparse:
        def add_chunks(self, chunks: list[Chunk]) -> int:
            written.extend(f"bm25:{chunk.id}" for chunk in chunks)
            return len(chunks)

        def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
            return []

    retriever = HybridRetriever(_Dense(), sparse=_Sparse())  # type: ignore[arg-type]
    count = await retriever.add_chunks(
        [Chunk(id="c1", text="a", document_id="d"), Chunk(id="c2", text="b", document_id="d")]
    )

    assert count == 2
    assert written == ["c1", "c2", "bm25:c1", "bm25:c2"]


async def test_search_handles_empty_candidates() -> None:
    retriever = HybridRetriever(
        _StubDense({}), sparse=_StubSparse({}), reranker=_StubReranker()  # type: ignore[arg-type]
    )

    assert await retriever.search("没有命中", top_k=5) == []

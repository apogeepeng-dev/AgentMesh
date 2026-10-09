"""混合检索：稠密 + 稀疏，可叠加 cross-encoder 重排。

**融合方式为什么用 RRF（Reciprocal Rank Fusion）而不是分数加权**：
    BM25 的分数是无上界的词法匹配分、余弦相似度在 [-1,1]，两者**量纲不可比**。
    做分数归一化（min-max / z-score）会引入"候选集大小决定权重"的副作用——同一查询
    在不同 k 下权重都不同。RRF 只用**排名**：``score = Σ 1/(rrf_k + rank)``，
    无参数需要调（``rrf_k`` 取 60 是业界常用默认），对两条通路的分数尺度天然免疫。

**消融实验的四种组合**（本模块都支持，由 ``dense`` / ``sparse`` / ``reranker`` 是否传决定）：
    ===========================  ==========================================
    基线                          仅稠密，直接取 top-k
    + 重排                        稠密召回 top-N → cross-encoder 精排 top-k
    + 混合                        稠密 + 稀疏 → RRF 融合 → top-k
    + 混合 + 重排                 稠密 + 稀疏 → RRF → cross-encoder → top-k
    ===========================  ==========================================

**一个必须守住的实验纪律**：四条臂必须共用**同一份 chunk 与同一份向量**。
本模块的 ``add_chunks`` 只负责写入，切块与编码都由调用方做一次，
否则"效果差异"里会混入切块差异。
"""

from __future__ import annotations

from collections.abc import Sequence

from app.rag.retriever import Retriever
from app.rag.vector_store import Chunk, ScoredChunk

DEFAULT_RRF_K = 60
DEFAULT_CANDIDATE_K = 20


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[ScoredChunk]],
    *,
    rrf_k: int = DEFAULT_RRF_K,
    weights: Sequence[float] | None = None,
) -> list[ScoredChunk]:
    """按排名融合多路召回结果，返回去重后的降序列表。

    ``weights`` 用于给不同通路加权（默认等权）。同 id 的 chunk 取首次出现的对象，
    但分数累加——只保留一个 ``ScoredChunk`` 实例，避免下游按 id 去重时丢分。
    """
    if not rankings:
        return []
    if weights is None:
        weights = [1.0] * len(rankings)
    if len(weights) != len(rankings):
        raise ValueError("weights 长度必须与 rankings 相同")

    fused: dict[str, float] = {}
    order: dict[str, Chunk] = {}
    for ranking, weight in zip(rankings, weights, strict=True):
        for rank, hit in enumerate(ranking, start=1):
            chunk_id = hit.chunk.id
            fused[chunk_id] = fused.get(chunk_id, 0.0) + weight / (rrf_k + rank)
            order.setdefault(chunk_id, hit.chunk)

    return [
        ScoredChunk(chunk=order[chunk_id], score=score)
        for chunk_id, score in sorted(fused.items(), key=lambda item: item[1], reverse=True)
    ]


class HybridRetriever:
    """稠密检索 + 可选稀疏检索 + 可选重排，接口与 :class:`Retriever` 一致。

    评测侧只要求 ``search(query, top_k) -> list[ScoredChunk]``，
    所以它能直接替换 ``Retriever`` 参与既有评测流程。
    """

    def __init__(
        self,
        dense: Retriever,
        *,
        sparse: object | None = None,
        reranker: object | None = None,
        candidate_k: int = DEFAULT_CANDIDATE_K,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> None:
        self._dense = dense
        self._sparse = sparse
        self._reranker = reranker
        self._candidate_k = max(candidate_k, 1)
        self._rrf_k = rrf_k

    @property
    def candidate_k(self) -> int:
        """召回池大小（重排只在池内工作）。"""
        return self._candidate_k

    @property
    def uses_sparse(self) -> bool:
        return self._sparse is not None

    @property
    def uses_rerank(self) -> bool:
        return self._reranker is not None

    async def add_chunks(self, chunks: Sequence[Chunk]) -> int:
        """写入已切好的 chunk：稠密与稀疏索引共用**同一份 chunk**。"""
        if not chunks:
            return 0
        count = await self._dense.add_chunks(chunks)
        if self._sparse is not None:
            self._sparse.add_chunks(chunks)  # type: ignore[attr-defined]
        return count

    async def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
        """召回 → （融合）→ （重排）→ top_k。"""
        # 有重排时必须多召回：只召回 top_k 的话重排无事可做
        pool = max(top_k, self._candidate_k) if self._reranker is not None else max(top_k, 1)

        dense_hits = await self._dense.search(query, top_k=pool)
        if self._sparse is None:
            candidates = list(dense_hits)
        else:
            sparse_hits = self._sparse.search(query, top_k=pool)  # type: ignore[attr-defined]
            candidates = reciprocal_rank_fusion([dense_hits, sparse_hits], rrf_k=self._rrf_k)

        if self._reranker is None:
            return candidates[:top_k]

        return await self._reranker.rerank(  # type: ignore[attr-defined]
            query, candidates[: self._candidate_k], top_k
        )

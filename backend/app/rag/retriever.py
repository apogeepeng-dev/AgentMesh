"""检索器（RAG retriever，对应 PROJECT_PLAN §12 / ITERATIONS 主题 1）。"""

from __future__ import annotations

from collections.abc import Sequence

from app.rag.embedder import Embedder
from app.rag.splitter import split_text
from app.rag.vector_store import Chunk, ScoredChunk, VectorStore


class Retriever:
    """文档入库 + 查询检索的单一入口。

    两条入库路径：
        - :meth:`add_document`：**定长字符切块**（基线，由 ``splitter`` 实现）
        - :meth:`add_chunks`：**结构感知切块**（由 ``chunker`` 产出，带 section/page 元数据）

    两者共用同一套检索与评测口径，因此可以直接对照"结构感知 vs 定长"的效果。
    """

    def __init__(self, vector_store: VectorStore, embedder: Embedder) -> None:
        self._store = vector_store
        self._embedder = embedder

    async def add_document(
        self, document_id: str, text: str, chunk_size: int = 500, overlap: int = 50
    ) -> int:
        """切分 + 嵌入 + 入库，返回分块数（定长切块，基线路径）。"""
        texts = split_text(text, chunk_size, overlap)
        if not texts:
            return 0
        # 批编码 + 批写入：真实模型与真实向量库下，逐条会慢一个量级
        vectors = await self._embedder.embed_batch(texts)
        await self._store.add_many(
            [
                (
                    Chunk(id=f"{document_id}-{index}", text=chunk_text, document_id=document_id),
                    vector,
                )
                for index, (chunk_text, vector) in enumerate(zip(texts, vectors, strict=True))
            ]
        )
        return len(texts)

    async def add_chunks(self, chunks: Sequence[Chunk]) -> int:
        """写入已切好的 chunk（结构感知路径）。

        嵌入用 ``embed_text``（含章节面包屑，让向量带上下文），
        存的是 ``text``（纯净原文，供展示与引用）。
        """
        if not chunks:
            return 0
        vectors = await self._embedder.embed_batch(
            [chunk.embed_text or chunk.text for chunk in chunks]
        )
        await self._store.add_many(list(zip(chunks, vectors, strict=True)))
        return len(chunks)

    async def search(
        self, query: str, top_k: int = 3, filters: dict[str, object] | None = None
    ) -> list[ScoredChunk]:
        """查询 → 向量 → top_k 相似分块（可按元数据等值过滤）。"""
        vector = await self._embedder.embed(query)
        return await self._store.search(vector, top_k, filters=filters)

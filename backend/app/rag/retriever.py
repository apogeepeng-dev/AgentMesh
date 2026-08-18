"""检索器（RAG retriever，对应 PROJECT_PLAN §12）。"""

from __future__ import annotations

from app.rag.embedder import Embedder
from app.rag.splitter import split_text
from app.rag.vector_store import Chunk, ScoredChunk, VectorStore


class Retriever:
    """文档入库 + 查询检索的单一入口。"""

    def __init__(self, vector_store: VectorStore, embedder: Embedder) -> None:
        self._store = vector_store
        self._embedder = embedder

    async def add_document(
        self, document_id: str, text: str, chunk_size: int = 500, overlap: int = 50
    ) -> int:
        """切分 + 嵌入 + 入库，返回分块数。"""
        chunks = split_text(text, chunk_size, overlap)
        for i, chunk_text in enumerate(chunks):
            vector = await self._embedder.embed(chunk_text)
            await self._store.add(
                Chunk(id=f"{document_id}-{i}", text=chunk_text, document_id=document_id),
                vector,
            )
        return len(chunks)

    async def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
        """查询 → 向量 → top_k 相似分块。"""
        vector = await self._embedder.embed(query)
        return await self._store.search(vector, top_k)

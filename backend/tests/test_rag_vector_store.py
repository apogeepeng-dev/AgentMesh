"""向量存储单测：cosine 相似度检索。"""

from __future__ import annotations

from app.rag.vector_store import Chunk, InMemoryVectorStore


async def test_search_orders_by_similarity() -> None:
    store = InMemoryVectorStore()
    await store.add(Chunk(id="a", text="cat", document_id="d1"), [1.0, 0.0])
    await store.add(Chunk(id="b", text="dog", document_id="d1"), [0.0, 1.0])

    results = await store.search([1.0, 0.1], top_k=2)

    assert [r.chunk.id for r in results] == ["a", "b"]
    assert results[0].score > results[1].score


async def test_search_zero_vector_returns_zero_scores() -> None:
    store = InMemoryVectorStore()
    await store.add(Chunk(id="a", text="cat", document_id="d1"), [1.0, 0.0])

    results = await store.search([0.0, 0.0], top_k=1)

    assert results[0].score == 0.0

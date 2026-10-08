"""向量库测试。

分两层：
    - **契约测试**：同一批用例跑在内存实现与 Qdrant 实现上，断言两者语义一致
      （同 id 覆盖、排序、top_k、元数据往返、过滤）。语义不一致会让对照实验失真。
    - **Qdrant 专有**：持久化、批量写入、按文档删除、集合自动创建。

Qdrant 用**本地进程内模式**（``location=":memory:"`` / 临时目录），不需要 Docker。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.rag.vector_store import (
    Chunk,
    InMemoryVectorStore,
    VectorStore,
    matches_filters,
)
from app.rag.vector_store_qdrant import QdrantVectorStore

pytest.importorskip("qdrant_client")


def _chunk(chunk_id: str, text: str, doc_id: str = "d1", **metadata: object) -> Chunk:
    return Chunk(id=chunk_id, text=text, document_id=doc_id, metadata=dict(metadata))


# ---------------------------------------------------------------- 契约测试


@pytest.fixture(params=["memory", "qdrant"])
async def store(request: pytest.FixtureRequest) -> AsyncIterator[VectorStore]:
    if request.param == "memory":
        yield InMemoryVectorStore()
    else:
        client = QdrantVectorStore(collection="contract")
        try:
            yield client
        finally:
            client.close()


async def test_add_and_search_returns_most_similar_first(store: VectorStore) -> None:
    await store.add(_chunk("c1", "供应商交付管理"), [1.0, 0.0])
    await store.add(_chunk("c2", "循环包装料箱"), [0.0, 1.0])
    await store.add(_chunk("c3", "交付与预警"), [0.9, 0.1])

    hits = await store.search([1.0, 0.0], top_k=3)

    assert [h.chunk.id for h in hits] == ["c1", "c3", "c2"]
    assert hits[0].score == pytest.approx(1.0, abs=1e-5)
    assert hits[0].chunk.text == "供应商交付管理"


async def test_top_k_is_respected(store: VectorStore) -> None:
    for index in range(5):
        await store.add(_chunk(f"c{index}", f"文本{index}"), [1.0, float(index)])

    assert len(await store.search([1.0, 0.0], top_k=2)) == 2


async def test_same_id_overwrites(store: VectorStore) -> None:
    """upsert 语义：同 id 覆盖，不产生重复。"""
    await store.add(_chunk("c1", "旧内容"), [1.0, 0.0])
    await store.add(_chunk("c1", "新内容"), [1.0, 0.0])

    hits = await store.search([1.0, 0.0], top_k=5)

    assert len(hits) == 1
    assert hits[0].chunk.text == "新内容"


async def test_metadata_round_trip(store: VectorStore) -> None:
    await store.add(
        _chunk(
            "c1",
            "正文",
            "NIO-ESG",
            section_path=["1. 供应商申请", "1.1 账号申请"],
            page_start=2,
            token_count=97,
        ),
        [1.0, 0.0],
    )

    hit = (await store.search([1.0, 0.0], top_k=1))[0]

    assert hit.chunk.document_id == "NIO-ESG"
    assert hit.chunk.metadata["section_path"] == ["1. 供应商申请", "1.1 账号申请"]
    assert hit.chunk.metadata["page_start"] == 2


async def test_filter_by_doc_id(store: VectorStore) -> None:
    await store.add(_chunk("c1", "A 文档内容", "doc-a"), [1.0, 0.0])
    await store.add(_chunk("c2", "B 文档内容", "doc-b"), [1.0, 0.0])

    hits = await store.search([1.0, 0.0], top_k=5, filters={"doc_id": "doc-b"})

    assert [h.chunk.id for h in hits] == ["c2"]


async def test_filter_by_metadata_field(store: VectorStore) -> None:
    await store.add(_chunk("c1", "中文", "d1", lang="cjk"), [1.0, 0.0])
    await store.add(_chunk("c2", "English", "d1", lang="latin"), [1.0, 0.0])

    hits = await store.search([1.0, 0.0], top_k=5, filters={"lang": "latin"})

    assert [h.chunk.id for h in hits] == ["c2"]


async def test_filter_matching_nothing_returns_empty(store: VectorStore) -> None:
    await store.add(_chunk("c1", "内容", "d1"), [1.0, 0.0])

    assert await store.search([1.0, 0.0], top_k=5, filters={"doc_id": "不存在"}) == []


async def test_search_on_empty_store_returns_empty(store: VectorStore) -> None:
    assert await store.search([1.0, 0.0], top_k=5) == []


# ---------------------------------------------------------------- 过滤规则单测


def test_matches_filters_semantics() -> None:
    chunk = _chunk("c1", "正文", "doc-a", lang="cjk")

    assert matches_filters(chunk, None) is True
    assert matches_filters(chunk, {}) is True
    assert matches_filters(chunk, {"doc_id": "doc-a"}) is True
    assert matches_filters(chunk, {"lang": "cjk"}) is True
    assert matches_filters(chunk, {"lang": "latin"}) is False
    assert matches_filters(chunk, {"doc_id": "doc-a", "lang": "cjk"}) is True


# ---------------------------------------------------------------- Qdrant 专有


async def test_batch_write_returns_count() -> None:
    store = QdrantVectorStore(collection="batch")
    try:
        count = await store.add_many(
            [(_chunk(f"c{i}", f"文本{i}"), [float(i), 1.0]) for i in range(10)]
        )
        assert count == 10
        assert await store.count() == 10
    finally:
        store.close()


async def test_persistence_across_reopen(tmp_path: Path) -> None:
    """本地模式的核心价值：进程重开后数据还在（对比内存实现无法持久化）。"""
    location = str(tmp_path / "qdrant")
    first = QdrantVectorStore(collection="persist", path=location)
    await first.add(_chunk("c1", "供应商交付管理", "doc-a", page_start=3), [1.0, 0.0])
    first.close()

    reopened = QdrantVectorStore(collection="persist", path=location)
    try:
        hits = await reopened.search([1.0, 0.0], top_k=1)
        assert [h.chunk.id for h in hits] == ["c1"]
        assert hits[0].chunk.metadata["page_start"] == 3
        assert await reopened.count() == 1
    finally:
        reopened.close()


async def test_delete_document_removes_only_that_doc() -> None:
    store = QdrantVectorStore(collection="delete_doc")
    try:
        await store.add_many(
            [
                (_chunk("a1", "A1", "doc-a"), [1.0, 0.0]),
                (_chunk("a2", "A2", "doc-a"), [1.0, 0.0]),
                (_chunk("b1", "B1", "doc-b"), [1.0, 0.0]),
            ]
        )

        await store.delete_document("doc-a")

        assert await store.count() == 1
        hits = await store.search([1.0, 0.0], top_k=5)
        assert [h.chunk.id for h in hits] == ["b1"]
    finally:
        store.close()


async def test_exact_mode_returns_same_as_memory() -> None:
    """精确模式下 Qdrant 必须与内存实现在**逐条排序**上完全一致。

    评测依赖这一点：近似检索会让同一配置两次跑出不同指标（实测 0.7917 vs 0.7083）。
    """
    vectors = {
        "c1": [1.0, 0.0, 0.0],
        "c2": [0.9, 0.1, 0.0],
        "c3": [0.0, 1.0, 0.0],
        "c4": [0.5, 0.5, 0.0],
    }
    memory = InMemoryVectorStore()
    qdrant = QdrantVectorStore(collection="exact", exact=True)
    try:
        for chunk_id, vector in vectors.items():
            await memory.add(_chunk(chunk_id, f"文本{chunk_id}"), vector)
            await qdrant.add(_chunk(chunk_id, f"文本{chunk_id}"), vector)

        query = [1.0, 0.05, 0.0]
        from_memory = await memory.search(query, top_k=4)
        from_qdrant = await qdrant.search(query, top_k=4)

        assert [h.chunk.id for h in from_qdrant] == [h.chunk.id for h in from_memory]
        for left, right in zip(from_qdrant, from_memory, strict=True):
            assert left.score == pytest.approx(right.score, abs=1e-5)
    finally:
        qdrant.close()


async def test_collection_is_created_lazily_with_vector_dim() -> None:
    """集合按首次写入的向量长度自动创建，调用方无需先声明维度。"""
    store = QdrantVectorStore(collection="lazy")
    try:
        await store.add(_chunk("c1", "文本"), [1.0] * 1024)
        hits = await store.search([1.0] * 1024, top_k=1)
        assert hits and hits[0].chunk.id == "c1"
    finally:
        store.close()

"""向量存储（对应 PROJECT_PLAN §12 / §16.3 Qdrant）。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Chunk:
    """一个文档分块。

    ``metadata`` 承载结构感知切块产出的溯源信息（section_path / page_start /
    content_type / token_count 等），``embed_text`` 是**待嵌入文本**——它与
    ``text`` 分离，因为主流做法是给嵌入文本加上章节面包屑让向量带上下文，
    而 ``text`` 保持原文纯净供展示与引用。
    """

    id: str
    text: str
    document_id: str
    metadata: dict = field(default_factory=dict)
    embed_text: str = ""


@dataclass
class ScoredChunk:
    """检索命中的分块 + 相似度分数。"""

    chunk: Chunk
    score: float


class VectorStore(ABC):
    """向量存储抽象。

    两个实现：
        - :class:`InMemoryVectorStore`：内存全量余弦（基线，便于对照与单测）
        - :class:`~app.rag.vector_store_qdrant.QdrantVectorStore`：真实向量库
          （ANN 索引、元数据过滤、持久化、增量写入）

    ``filters`` 是元数据等值过滤（如 ``{"doc_id": "NIO-ESG", "lang": "cjk"}``），
    两个实现语义必须一致，否则对照实验会失真。
    """

    @abstractmethod
    async def add(self, chunk: Chunk, vector: list[float]) -> None:
        """写入一个分块及其向量（同 id 覆盖）。"""

    async def add_many(self, items: Sequence[tuple[Chunk, list[float]]]) -> int:
        """批量写入（默认逐条；真实向量库应覆写为一次往返）。"""
        for chunk, vector in items:
            await self.add(chunk, vector)
        return len(items)

    @abstractmethod
    async def search(
        self, vector: list[float], top_k: int, filters: dict[str, Any] | None = None
    ) -> list[ScoredChunk]:
        """按余弦相似度返回 top_k 个最相似分块（降序），可按元数据等值过滤。"""


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def matches_filters(chunk: Chunk, filters: dict[str, Any] | None) -> bool:
    """元数据等值匹配（``Chunk.metadata`` 中的键；``doc_id`` 特指 ``document_id``）。

    两个实现共用同一份判定逻辑，保证过滤语义一致。
    """
    if not filters:
        return True
    for key, expected in filters.items():
        actual = chunk.document_id if key == "doc_id" else chunk.metadata.get(key)
        if actual != expected:
            return False
    return True


class InMemoryVectorStore(VectorStore):
    """内存向量存储（基线与单测用；不支持持久化，检索为全量 O(n) 余弦）。

    用 ``id → 位置`` 的索引做 O(1) upsert：批量灌入上千 chunk 时，
    逐条线性查找会退化成 O(n²)。
    """

    def __init__(self) -> None:
        self._chunks: list[Chunk] = []
        self._vectors: list[list[float]] = []
        self._by_id: dict[str, int] = {}

    def __len__(self) -> int:
        return len(self._chunks)

    async def add(self, chunk: Chunk, vector: list[float]) -> None:
        position = self._by_id.get(chunk.id)
        if position is None:  # 同 id 覆盖，与向量库的 upsert 语义一致
            self._by_id[chunk.id] = len(self._chunks)
            self._chunks.append(chunk)
            self._vectors.append(vector)
            return
        self._chunks[position] = chunk
        self._vectors[position] = vector

    async def add_many(self, items: Sequence[tuple[Chunk, list[float]]]) -> int:
        for chunk, vector in items:
            await self.add(chunk, vector)
        return len(items)

    async def search(
        self, vector: list[float], top_k: int, filters: dict[str, Any] | None = None
    ) -> list[ScoredChunk]:
        scored = [
            ScoredChunk(chunk=chunk, score=_cosine(vector, vec))
            for chunk, vec in zip(self._chunks, self._vectors, strict=True)
            if matches_filters(chunk, filters)
        ]
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:top_k]

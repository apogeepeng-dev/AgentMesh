"""向量存储（对应 PROJECT_PLAN §12 / §16.3 Qdrant）。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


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
    """向量存储抽象。Qdrant 实现后置（Phase 12），MVP 用内存。"""

    @abstractmethod
    async def add(self, chunk: Chunk, vector: list[float]) -> None:
        """写入一个分块及其向量。"""

    @abstractmethod
    async def search(self, vector: list[float], top_k: int) -> list[ScoredChunk]:
        """按余弦相似度返回 top_k 个最相似分块（降序）。"""


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class InMemoryVectorStore(VectorStore):
    """内存向量存储（MVP；Qdrant 后置）。"""

    def __init__(self) -> None:
        self._chunks: list[Chunk] = []
        self._vectors: list[list[float]] = []

    async def add(self, chunk: Chunk, vector: list[float]) -> None:
        self._chunks.append(chunk)
        self._vectors.append(vector)

    async def search(self, vector: list[float], top_k: int) -> list[ScoredChunk]:
        scored = [
            ScoredChunk(chunk=chunk, score=_cosine(vector, vec))
            for chunk, vec in zip(self._chunks, self._vectors, strict=True)
        ]
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:top_k]

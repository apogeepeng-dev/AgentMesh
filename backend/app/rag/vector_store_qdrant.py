"""Qdrant 向量库实现（ANN 索引 + 元数据过滤 + 持久化 + 增量写入）。

**为什么默认用本地模式而不是 Docker**：
    ``QdrantClient(path=...)`` 起的是**真实的 Qdrant 引擎**（Rust 实现，进程内），
    不依赖 Docker 就能拿到本地持久化与 ANN 索引；``QdrantClient(url=...)`` 连服务端。
    这样开发/评测/单测都不需要先起容器，部署时用环境变量切到 server 模式即可。

**与内存实现的两个语义对齐点（否则对照实验会失真）**：
    1. **同 id 覆盖**：Qdrant 的 upsert 天然覆盖，``InMemoryVectorStore`` 也改成了覆盖语义。
    2. **过滤语义**：两边共用 ``matches_filters`` 的等值匹配规则；Qdrant 侧把同一份
       ``filters`` 翻译成 ``Filter``（``doc_id`` 映射到 payload 的 ``doc_id``）。

**payload 设计**：正文存 ``text``，检索用文本 ``embed_text`` 不存（它只是嵌入的输入，
存下来反而占空间）；结构元数据（section_path / page / token_count / lang …）整体存进
payload，检索命中后可直接用于引用溯源，无需回表。

**踩坑：Qdrant 的 point id 只接受无符号整数或合法 UUID**，而本项目的 ``chunk_id``
是可读字符串（如 ``LIMS实验室资质使用手册-0001``）。这里用**确定性 UUIDv5** 映射：
同一个 ``chunk_id`` 永远映射到同一个 point id，因此 upsert 与"重新灌库覆盖"
的语义都成立；原始可读 id 放进 payload 的 ``chunk_id`` 字段，读取时还原。
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from app.rag.vector_store import Chunk, ScoredChunk, VectorStore

DEFAULT_COLLECTION = "agentmesh_chunks"
# 固定命名空间：跨进程、跨机器稳定，保证 chunk_id → point id 的映射可复现
_POINT_NAMESPACE = uuid.UUID("6f1b7c2e-4a3d-4c9b-9f2a-8d5e0b1c7a34")


def to_point_id(chunk_id: str) -> str:
    """把可读 chunk id 映射成 Qdrant 接受的 UUID（确定性）。"""
    try:
        return str(uuid.UUID(chunk_id))  # 已经是 UUID 就直接用
    except ValueError:
        return str(uuid.uuid5(_POINT_NAMESPACE, chunk_id))


class QdrantVectorStore(VectorStore):
    """Qdrant 向量存储（本地进程内或远程服务端）。"""

    def __init__(
        self,
        *,
        collection: str = DEFAULT_COLLECTION,
        path: str | None = None,
        url: str | None = None,
        api_key: str | None = None,
        dim: int | None = None,
        exact: bool = False,
    ) -> None:
        """``path`` 走本地持久化；``url`` 走服务端；两者都不给则用内存模式。

        ``dim`` 可以不传：首次写入时按向量长度自动建集合（便于测试）。

        ``exact=True`` 时禁用 ANN 近似、走精确 KNN。**评测场景必须开启**：
        实测同一配置两次跑出 `Recall@5` 0.7917 与 0.7083——近似检索的结果会随
        索引状态漂移，指标不可复现。生产环境用默认（近似）换速度，
        两者的一致性由契约测试锁住。
        """
        try:
            from qdrant_client import QdrantClient
        except ImportError as exc:  # pragma: no cover - 依赖缺失时的明确提示
            raise RuntimeError(
                "缺少 qdrant-client，无法使用 Qdrant 向量库。请安装：pip install qdrant-client"
            ) from exc

        self.collection = collection
        self._exact = exact
        self._dim = dim
        if url:
            self._client = QdrantClient(url=url, api_key=api_key)
        else:
            # path=None 即内存模式（测试用）；给 path 则本地持久化
            self._client = QdrantClient(path=path) if path else QdrantClient(location=":memory:")

    # ---- 内部：集合管理 ----
    def _ensure_collection(self, dim: int) -> None:
        from qdrant_client.models import Distance, VectorParams

        if self._client.collection_exists(self.collection):
            return
        self._client.create_collection(
            collection_name=self.collection,
            vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
        )
        self._dim = dim

    def _payload(self, chunk: Chunk) -> dict[str, Any]:
        payload: dict[str, Any] = {"text": chunk.text, "doc_id": chunk.document_id}
        payload.update(chunk.metadata)
        payload["chunk_id"] = chunk.id  # 显式覆盖，保证可读 id 一定可还原
        return payload

    @staticmethod
    def _to_filter(filters: dict[str, Any] | None) -> Any:
        if not filters:
            return None
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        return Filter(
            must=[
                FieldCondition(key=key, match=MatchValue(value=value))
                for key, value in filters.items()
            ]
        )

    @staticmethod
    def _to_chunk(point: Any) -> Chunk:
        payload = dict(point.payload or {})
        text = str(payload.pop("text", ""))
        document_id = str(payload.pop("doc_id", ""))
        # 还原原始可读 id（point id 是我们映射出来的 UUID）
        chunk_id = str(payload.pop("chunk_id", point.id))
        return Chunk(
            id=chunk_id,
            text=text,
            document_id=document_id,
            metadata=payload,
        )

    # ---- VectorStore 接口 ----
    async def add(self, chunk: Chunk, vector: list[float]) -> None:
        await self.add_many([(chunk, vector)])

    async def add_many(self, items: list[tuple[Chunk, list[float]]]) -> int:
        """批量写入（一次网络往返，比逐条快一个量级）。"""
        if not items:
            return 0
        self._ensure_collection(len(items[0][1]))

        from qdrant_client.models import PointStruct

        points = [
            PointStruct(
                id=to_point_id(chunk.id), vector=list(vector), payload=self._payload(chunk)
            )
            for chunk, vector in items
        ]
        # 客户端是同步的，放线程池避免阻塞事件循环
        await asyncio.to_thread(
            self._client.upsert, collection_name=self.collection, points=points, wait=True
        )
        return len(points)

    async def search(
        self, vector: list[float], top_k: int, filters: dict[str, Any] | None = None
    ) -> list[ScoredChunk]:
        if not self._client.collection_exists(self.collection):
            return []

        search_params = None
        if self._exact:
            from qdrant_client.models import SearchParams

            search_params = SearchParams(exact=True)

        response = await asyncio.to_thread(
            self._client.query_points,
            collection_name=self.collection,
            query=list(vector),
            limit=top_k,
            query_filter=self._to_filter(filters),
            search_params=search_params,
            with_payload=True,
        )
        return [
            ScoredChunk(chunk=self._to_chunk(point), score=float(point.score))
            for point in response.points
        ]

    # ---- 运维辅助 ----
    def recreate(self) -> None:
        """删除并重建集合。

        评测场景必须调用：本地持久化模式下集合会留存上一次的点，
        不清理会**静默污染指标**（旧语料混进检索结果）。
        """
        if self._client.collection_exists(self.collection):
            self._client.delete_collection(self.collection)

    async def count(self) -> int:
        if not self._client.collection_exists(self.collection):
            return 0
        result = await asyncio.to_thread(
            self._client.count, collection_name=self.collection, exact=True
        )
        return int(result.count)

    async def delete_document(self, doc_id: str) -> None:
        """按文档删除（增量重建索引时用）。"""
        if not self._client.collection_exists(self.collection):
            return
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        await asyncio.to_thread(
            self._client.delete,
            collection_name=self.collection,
            points_selector=Filter(
                must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]
            ),
            wait=True,
        )

    def close(self) -> None:
        self._client.close()

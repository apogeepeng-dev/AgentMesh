"""Cross-encoder 重排器。

**为什么需要**：基线是"双塔召回 → 直接取 top-k"。双塔把 query 与 doc 各自编码成
一个向量，二者在编码阶段**没有交互**，所以只能表达粗粒度相似；cross-encoder 把
(query, doc) 拼成一对送进同一个模型，能做真正的相关性打分，代价是无法预先建索引。

因此标准做法是**两阶段**：双塔召回 top-N（N 远大于 k）→ cross-encoder 精排取 top-k。
本模块只负责第二阶段，召回候选由调用方（``HybridRetriever``）给出。

**收益的边界（实测修正）**：当召回池 ``N > k`` 时，重排不只是给候选重新排序，
而是**从 N 条里重新挑 k 条**，所以 **Recall@k 也会上升**——它能把原本排在第 k+1~N 位的
正确 chunk 提进前 k。只有当 ``N == k`` 时，重排才"只改顺序、不动 Recall@k"。
（最初本模块的注释写成"Recall@k 不会变"，那是 N==k 的特例，被消融实验数据推翻后已改正。）
"""

from __future__ import annotations

import asyncio
import math
import os
from abc import ABC, abstractmethod
from collections.abc import Sequence

from app.rag.model_paths import load_target
from app.rag.vector_store import ScoredChunk

DEFAULT_MODEL_NAME = "BAAI/bge-reranker-v2-m3"
DEFAULT_BATCH_SIZE = 16
DEFAULT_MAX_LENGTH = 512


class Reranker(ABC):
    """重排器契约。"""

    @abstractmethod
    async def rerank(
        self, query: str, candidates: Sequence[ScoredChunk], top_k: int
    ) -> list[ScoredChunk]:
        """对候选重新打分并返回前 ``top_k``（按新分数降序）。"""

    @classmethod
    @abstractmethod
    def describe(cls) -> str:
        """一句话描述（写进评测报告的配置段）。"""


class BgeReranker(Reranker):
    """``BAAI/bge-reranker-v2-m3``（多语言 cross-encoder）。

    与 :class:`~app.rag.embedder_bge.BgeM3Embedder` 保持同样的工程处理：
    懒加载、类级缓存（避免多处重复加载 2GB 权重）、``asyncio.to_thread`` 避免阻塞事件循环。
    """

    _cache: dict[tuple[str, str | None], object] = {}

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL_NAME,
        *,
        device: str | None = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
        max_length: int = DEFAULT_MAX_LENGTH,
        cache_dir: str | None = None,
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self.max_length = max_length
        self.cache_dir = cache_dir or os.environ.get("AGENTMESH_MODEL_CACHE") or None
        self._model: object | None = None

    def _load(self) -> object:
        if self._model is not None:
            return self._model

        key = (self.model_name, self.device)
        cached = BgeReranker._cache.get(key)
        if cached is not None:
            self._model = cached
            return cached

        os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:  # pragma: no cover - 依赖缺失时的明确提示
            raise RuntimeError(
                "缺少 sentence-transformers，无法使用 cross-encoder 重排。"
                "请安装：pip install sentence-transformers"
            ) from exc

        model = CrossEncoder(
            # 同 embedder：优先本地 snapshot，避免离线环境下"回连 Hub 超时"
            # 被误报成模型仓库缺文件
            load_target(self.model_name, self.cache_dir),
            device=self.device,
            max_length=self.max_length,
            cache_folder=self.cache_dir,
        )
        BgeReranker._cache[key] = model
        self._model = model
        return model

    def _predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        model = self._load()
        scores = model.predict(pairs, batch_size=self.batch_size)  # type: ignore[attr-defined]
        return [float(value) for value in scores]

    async def rerank(
        self, query: str, candidates: Sequence[ScoredChunk], top_k: int
    ) -> list[ScoredChunk]:
        if not candidates or top_k <= 0:
            return []

        pairs = [(query, hit.chunk.text) for hit in candidates]
        raw = await asyncio.to_thread(self._predict, pairs)

        # 转成 (0,1) 的相似度：原始输出是 logit，直接当分数不利于跨模型比较与阅读。
        rescored = [
            ScoredChunk(chunk=hit.chunk, score=1.0 / (1.0 + math.exp(-value)))
            for hit, value in zip(candidates, raw, strict=True)
        ]
        rescored.sort(key=lambda hit: hit.score, reverse=True)
        return rescored[:top_k]

    @classmethod
    def describe(cls) -> str:
        return (
            f"{DEFAULT_MODEL_NAME}（cross-encoder 重排，"
            "若下载失败可设 HF_ENDPOINT=https://hf-mirror.com）"
        )

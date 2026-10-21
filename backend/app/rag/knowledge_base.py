"""知识库服务：把 RAG 链路组装成**产品可用**的检索能力（ITERATIONS 主题 1 收尾）。

与评测侧（``app/evaluator/retrieval_runner.py``）的分工不同，两边刻意不共用同一层：

- **评测**要"同一份 chunk 跑四条对照臂"，所以强制把"索引"与"测量"拆开
  （``index_corpus`` / ``evaluate_indexed``），且必须可复现（内存向量库 + exact 检索）。
- **产品**要"启动即可查、支持增量入库、延迟可接受"，所以做成进程级单例：
  bge-m3 懒加载（首次查询才拉 2.2GB 权重）、向量库可持久化、
  BM25 索引与稠密索引**共用同一份 chunk**（否则融合的就是两批不同的分块）。

检索链路：文本 → 结构感知切块 → bge-m3 稠密编码 → 向量库
          → HybridRetriever（稠密 + BM25 稀疏 → RRF 融合）→ cross-encoder 重排 → top_k
"""

from __future__ import annotations

import importlib.util
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.config import Settings, get_settings
from app.rag.chunker import chunk_document
from app.rag.embedder import Embedder
from app.rag.hybrid import HybridRetriever
from app.rag.loader import load_pdf_pages
from app.rag.retriever import Retriever
from app.rag.sparse import BM25Index
from app.rag.vector_store import Chunk, InMemoryVectorStore, ScoredChunk, VectorStore

logger = logging.getLogger(__name__)

#: 切块默认值（与评测侧"定长 500 / 重叠 50"的主口径一致，便于对照）
DEFAULT_MAX_TOKENS = 500
DEFAULT_OVERLAP_TOKENS = 50
#: 重排前的召回池大小（重排只在池内重挑，池太小重排无事可做）
DEFAULT_CANDIDATE_K = 20


def sentence_transformers_available() -> bool:
    """bge-m3 / reranker 的重依赖是否可用。

    只做 import 探测，**不加载模型**——真实权重 2.2GB，加载要几十秒，
    不能放在启动路径上。
    """
    return importlib.util.find_spec("sentence_transformers") is not None


@dataclass(frozen=True)
class KnowledgeStats:
    """知识库当前状态（供 API 汇报，让人知道"检索为什么没结果"）。"""

    documents: int
    chunks: int
    embedder: str
    sparse: bool
    rerank: bool


class KnowledgeBase:
    """文档入库 + 混合检索的单一入口（产品侧）。"""

    def __init__(
        self,
        *,
        vector_store: VectorStore,
        embedder: Embedder,
        reranker: object | None = None,
        candidate_k: int = DEFAULT_CANDIDATE_K,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
        prepend_breadcrumb: bool = True,
    ) -> None:
        self._embedder = embedder
        self._sparse = BM25Index()
        self._dense = Retriever(vector_store, embedder)
        self._retriever = HybridRetriever(
            self._dense,
            sparse=self._sparse,
            reranker=reranker,
            candidate_k=candidate_k,
        )
        self._reranker = reranker
        self._max_tokens = max_tokens
        self._overlap_tokens = overlap_tokens
        self._prepend_breadcrumb = prepend_breadcrumb
        # document_id → chunk 数；同时用来判断"知识库是否为空"
        self._chunks_by_document: dict[str, int] = {}

    # ---- 入库 ----
    async def add_document(
        self,
        document_id: str,
        title: str,
        *,
        text: str | None = None,
        path: str | Path | None = None,
    ) -> int:
        """入库一篇文档，返回 chunk 数。

        两种输入：
        - ``text``：直接给正文（最快，适合贴一段制度/FAQ）
        - ``path``：给本地文件路径，按扩展名解析（PDF 走 ``load_pdf_pages``，
          保留页码边界，结构识别才拿得到章节）

        重复入库同一 ``document_id`` 时，向量库是 upsert 语义（同 id 覆盖），
        BM25 也是按 id 幂等覆盖——但**旧的、本次没生成的 chunk 不会被删除**，
        因此换切块参数重灌前应先清空（评测侧用 ``recreate()``；产品侧见待办）。
        """
        pages = self._load_pages(text=text, path=path)
        if not pages:
            raise ValueError("文档内容为空：text 与 path 至少给一个，且解析后不能为空")

        result = chunk_document(
            document_id,
            title,
            pages,
            max_tokens=self._max_tokens,
            overlap_tokens=self._overlap_tokens,
            prepend_breadcrumb=self._prepend_breadcrumb,
        )
        chunks = [
            # 嵌入用 embed_text（带章节面包屑），存 text（纯净原文，供展示与引用）
            Chunk(
                id=chunk.chunk_id,
                text=chunk.content,
                document_id=document_id,
                metadata=chunk.to_metadata(),
                embed_text=chunk.embed_text,
            )
            for chunk in result.chunks
        ]
        if not chunks:
            raise ValueError(f"文档 {document_id} 切块结果为空")

        await self._retriever.add_chunks(chunks)  # 稠密 + 稀疏共用同一份 chunk
        self._chunks_by_document[document_id] = len(chunks)
        if result.notes:
            logger.info("文档 %s 切块降级说明: %s", document_id, "；".join(result.notes))
        return len(chunks)

    async def search(self, query: str, top_k: int = 5) -> list[ScoredChunk]:
        """混合检索 + 重排，返回 top_k。"""
        if not query.strip():
            return []
        return await self._retriever.search(query, top_k=top_k)

    # ---- 状态 ----
    @property
    def has_documents(self) -> bool:
        """知识库是否已有内容。

        **用它决定要不要给 Agent 注册检索工具**：空库注册了只会让模型白跑一轮
        工具调用、拿到"未找到相关内容"，既慢又污染对话。
        """
        return bool(self._chunks_by_document)

    def stats(self) -> KnowledgeStats:
        describe = getattr(type(self._embedder), "describe", None)
        return KnowledgeStats(
            documents=len(self._chunks_by_document),
            chunks=sum(self._chunks_by_document.values()),
            embedder=describe() if callable(describe) else type(self._embedder).__name__,
            sparse=True,
            rerank=self._reranker is not None,
        )

    @property
    def retriever(self) -> HybridRetriever:
        """供 ``build_knowledge_search_tool`` 使用的检索器。"""
        return self._retriever

    # ---- 私有 ----
    @staticmethod
    def _load_pages(*, text: str | None, path: str | Path | None) -> list[str]:
        """把两种输入统一成"按页的文本列表"（PDF 保留页边界）。

        空白页直接过滤掉：否则 ``"   "`` 这种文本会一路走到切块器，
        报出"切块结果为空"——那个错误对调用方没有意义（真正的问题是没给内容）。
        """
        if text is not None:
            stripped = text.strip()
            return [stripped] if stripped else []
        if path is None:
            return []
        target = Path(path)
        if not target.exists():
            raise ValueError(f"文件不存在: {target}")
        if target.suffix.lower() == ".pdf":
            pages = [page.text for page in load_pdf_pages(target)]
        else:
            pages = [target.read_text(encoding="utf-8", errors="replace")]
        return [page.strip() for page in pages if page.strip()]


# ---------------- 工厂：从配置组装生产实例 ----------------


def build_knowledge_base(settings: Settings) -> KnowledgeBase:
    """按配置组装真实知识库（bge-m3 + 可选 Qdrant + 可选重排）。"""
    # 重依赖在此处才导入：单测注入假 embedder 时不碰 torch
    from app.rag.embedder_bge import BgeM3Embedder

    embedder: Embedder = BgeM3Embedder()

    store: VectorStore
    if settings.vector_store == "qdrant":
        from app.rag.vector_store_qdrant import QdrantVectorStore

        store = QdrantVectorStore(
            collection=settings.knowledge_collection,
            path=settings.qdrant_path,
            url=settings.qdrant_url,
        )
    else:
        store = InMemoryVectorStore()

    reranker: object | None = None
    if settings.knowledge_rerank and sentence_transformers_available():
        from app.rag.reranker import BgeReranker

        # 允许指定更轻的重排模型：bge-reranker-v2-m3 在 CPU 上单查询要 15.6s，
        # 交互式场景通常换成 mmarco-mMiniLMv2 这类小模型（评测里约 0.85s/查询）
        if settings.knowledge_rerank_model:
            reranker = BgeReranker(settings.knowledge_rerank_model)
        else:
            reranker = BgeReranker()

    return KnowledgeBase(
        vector_store=store,
        embedder=embedder,
        reranker=reranker,
        candidate_k=settings.knowledge_candidate_k,
        max_tokens=settings.knowledge_max_tokens,
        overlap_tokens=settings.knowledge_overlap_tokens,
    )


@lru_cache
def resolve_knowledge_base() -> KnowledgeBase | None:
    """按 ``AGENTMESH_KNOWLEDGE`` 决定是否启用知识库（进程级单例）。

    - ``off``（默认）：不启用。RAG 依赖 2.2GB 模型，默认开启会让所有人首次请求都卡住。
    - ``auto``：依赖装了就启用，没装就静默降级为"无知识库"。
    - ``on``：必须启用；依赖缺失直接抛错（fail fast，而不是悄悄降级成"检索不到"）。
    """
    settings = get_settings()
    mode = settings.knowledge.lower()

    if mode == "off":
        return None
    if mode == "auto" and not sentence_transformers_available():
        logger.warning(
            "AGENTMESH_KNOWLEDGE=auto 但缺少 sentence-transformers，知识库未启用。"
            "如需启用：pip install '.[rag]'"
        )
        return None
    if mode not in {"off", "auto", "on"}:
        raise ValueError(f"未知 AGENTMESH_KNOWLEDGE 取值: {settings.knowledge}（应为 off|auto|on）")

    try:
        return build_knowledge_base(settings)
    except Exception:
        if mode == "on":
            raise
        logger.exception("知识库初始化失败，已降级为不启用")
        return None

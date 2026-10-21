"""知识库路由：文档入库 / 检索 / 状态（对应 PROJECT_PLAN §17 RAG 端点）。

设计要点：

- 知识库未启用（``AGENTMESH_KNOWLEDGE=off`` 或依赖缺失）时统一返回 **503**，
  并说明怎么启用——而不是给一个"能调但永远检索不到"的假成功。
- 入库与检索是**同步语义**（切块 + 编码在请求内完成）：文档大时确实慢，
  但返回的是"真的可查"，不会出现"接口成功、后台还在索引"的假象。
- 检索结果带溯源字段（doc_title / section_path / page），供前端渲染引用。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_knowledge_base_service
from app.api.schemas import (
    KnowledgeDocumentCreate,
    KnowledgeDocumentResult,
    KnowledgeHit,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    KnowledgeStatsResponse,
)
from app.rag.knowledge_base import KnowledgeBase

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])

_UNAVAILABLE = (
    "知识库未启用。设置环境变量 AGENTMESH_KNOWLEDGE=on"
    "（需先安装依赖：pip install '.[rag]'）后重启服务。"
)


def _require(kb: KnowledgeBase | None) -> KnowledgeBase:
    if kb is None:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE)
    return kb


@router.post("/documents", response_model=KnowledgeDocumentResult, status_code=201)
async def add_document(
    payload: KnowledgeDocumentCreate,
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge_base_service)],
) -> KnowledgeDocumentResult:
    """把一篇文档切块 + 编码 + 入索引。"""
    base = _require(kb)
    document_id = payload.document_id or payload.title
    try:
        chunks = await base.add_document(
            document_id, payload.title, text=payload.text, path=payload.path
        )
    except ValueError as exc:
        # 输入问题（内容为空 / 文件不存在）→ 400，而不是 500
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return KnowledgeDocumentResult(
        document_id=document_id, title=payload.title, chunks=chunks
    )


@router.post("/search", response_model=KnowledgeSearchResponse)
async def search(
    payload: KnowledgeSearchRequest,
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge_base_service)],
) -> KnowledgeSearchResponse:
    """混合检索 + 重排（与 ``knowledge_search`` 工具走同一条链路）。"""
    base = _require(kb)
    if payload.top_k < 1:
        raise HTTPException(status_code=400, detail="top_k 必须 >= 1")

    hits = await base.search(payload.query, top_k=payload.top_k)
    return KnowledgeSearchResponse(
        query=payload.query,
        reranked=base.stats().rerank,
        hits=[
            KnowledgeHit(
                text=hit.chunk.text,
                score=hit.score,
                document_id=hit.chunk.document_id,
                doc_title=_meta_str(hit.chunk.metadata, "doc_title"),
                section_path=_meta_path(hit.chunk.metadata),
                page_start=_meta_int(hit.chunk.metadata, "page_start"),
                page_end=_meta_int(hit.chunk.metadata, "page_end"),
            )
            for hit in hits
        ],
    )


@router.get("/stats", response_model=KnowledgeStatsResponse)
async def stats(
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge_base_service)],
) -> KnowledgeStatsResponse:
    """知识库状态：文档数 / chunk 数 / 用的什么 embedder / 是否开重排。"""
    base = _require(kb)
    current = base.stats()
    return KnowledgeStatsResponse(
        documents=current.documents,
        chunks=current.chunks,
        embedder=current.embedder,
        sparse=current.sparse,
        rerank=current.rerank,
    )


def _meta_str(metadata: dict[str, object], key: str) -> str | None:
    value = (metadata or {}).get(key)
    return str(value) if value else None


def _meta_int(metadata: dict[str, object], key: str) -> int | None:
    value = (metadata or {}).get(key)
    return value if isinstance(value, int) else None


def _meta_path(metadata: dict[str, object]) -> list[str]:
    value = (metadata or {}).get("section_path")
    if isinstance(value, list):
        return [str(part) for part in value]
    return []

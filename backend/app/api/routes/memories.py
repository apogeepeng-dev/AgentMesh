"""长期记忆路由：查看、检索、写入、删除。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_memory_service
from app.api.schemas import MemoryCreate
from app.runtime.memory.long_term import MemoryService

router = APIRouter(prefix="/api/memories", tags=["memories"])


def _service(service: MemoryService | None) -> MemoryService:
    if service is None:
        raise HTTPException(status_code=503, detail="长期记忆未启用（AGENTMESH_MEMORY=on）")
    return service


@router.get("")
async def list_memories(
    service: Annotated[MemoryService | None, Depends(get_memory_service)],
    scope: str = Query("session", pattern="^(session|global)$"),
    scope_id: str | None = None,
    query: str | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> list[dict]:
    """列出/检索记忆。提供 query 时走召回打分，否则按时间倒序。"""
    memory = _service(service)
    if query:
        records = await memory.recall(
            query, scope=scope, scope_id=scope_id, limit=limit
        )
    else:
        records = await memory.list_memories(
            scope=scope, scope_id=scope_id, limit=limit
        )
    return [record.to_dict() for record in records]


@router.post("", status_code=201)
async def create_memory(
    payload: MemoryCreate,
    service: Annotated[MemoryService | None, Depends(get_memory_service)],
) -> dict:
    """写入一条记忆（显式接口，和 Agent 的 remember 工具等价）。"""
    memory = _service(service)
    try:
        record = await memory.remember(
            payload.content,
            scope=payload.scope,
            scope_id=payload.scope_id,
            tags=payload.tags,
            importance=payload.importance,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return record.to_dict()


@router.delete("/{memory_id}")
async def delete_memory(
    memory_id: str,
    service: Annotated[MemoryService | None, Depends(get_memory_service)],
) -> dict:
    """删除一条记忆。"""
    memory = _service(service)
    if not await memory.delete(memory_id):
        raise HTTPException(status_code=404, detail="记忆不存在")
    return {"deleted": memory_id}

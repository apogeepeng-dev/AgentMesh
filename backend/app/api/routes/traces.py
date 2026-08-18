"""Trace 路由：查询一次任务的结构化 Trace。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_agent_service
from app.observability.trace import Trace
from app.services.agent_service import AgentService

router = APIRouter(prefix="/api/traces", tags=["traces"])


@router.get("/{task_id}", response_model=Trace)
async def get_trace(
    task_id: str,
    service: Annotated[AgentService, Depends(get_agent_service)],
) -> Trace:
    """返回某任务的完整 Trace（事件聚合 + latency + tokens/cost）。"""
    trace = await service.get_trace(task_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return trace

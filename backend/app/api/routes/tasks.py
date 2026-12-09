"""Task 路由：创建 / 查询 / 运行 / SSE 流 / 事件回放。"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.api.deps import get_agent_service
from app.api.schemas import TaskCreate
from app.dao.entities import StoredEvent, Task
from app.services.agent_service import AgentService

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.post("", response_model=Task, status_code=201)
async def create_task(
    payload: TaskCreate,
    service: Annotated[AgentService, Depends(get_agent_service)],
) -> Task:
    """创建任务。"""
    return await service.create_task(payload.goal, payload.model_id, payload.session_id)


@router.get("", response_model=list[Task])
async def list_tasks(
    service: Annotated[AgentService, Depends(get_agent_service)],
    session_id: str | None = None,
) -> list[Task]:
    """列出任务，可按 session_id 过滤。"""
    return await service.list_tasks(session_id)


@router.get("/{task_id}", response_model=Task)
async def get_task(
    task_id: str,
    service: Annotated[AgentService, Depends(get_agent_service)],
) -> Task:
    """按 id 查任务。"""
    task = await service.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


@router.post("/{task_id}/run", response_model=Task, status_code=202)
async def run_task(
    task_id: str,
    service: Annotated[AgentService, Depends(get_agent_service)],
) -> Task:
    """后台启动任务，立即返回 202。"""
    try:
        return await service.run_task(task_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

# POST /api/tasks/{id}/stop → AgentSession.abort() → controller.abort()
@router.post("/{task_id}/stop", response_model=Task, status_code=202)
async def stop_task(
    task_id: str,
    service: Annotated[AgentService, Depends(get_agent_service)],
) -> Task:
    """请求停止任务（幂等）。

    立即返回 202，不等 Agent 真正结束：中止在下一个检查点生效
    （流式 chunk 之间 / 每个工具调用之前 / 每轮循环开头），
    之后由后台会话把最终状态落库为 ``aborted``。

    对此前已完成/失败/从未运行的任务调用本接口**不会**改写其状态。
    """
    try:
        task, _aborted = await service.stop_task(task_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return task


@router.get("/{task_id}/stream")
async def stream_task(
    task_id: str,
    service: Annotated[AgentService, Depends(get_agent_service)],
) -> StreamingResponse:
    """SSE 实时事件流，直到 [DONE]。"""

    async def gen():
        try:
            queue = service.get_queue(task_id)
        except KeyError:
            yield 'data: {"error": "任务尚未运行"}\n\n'
            return
        while True:
            item = await queue.get()
            if item is None:
                yield "data: [DONE]\n\n"
                return
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.get("/{task_id}/events", response_model=list[StoredEvent])
async def replay_events(
    task_id: str,
    service: Annotated[AgentService, Depends(get_agent_service)],
    after: Annotated[int, Query(ge=0)] = 0,
) -> list[StoredEvent]:
    """事件回放（SSE 断线重连）：返回 seq > after 的 durable 事件。"""
    return await service.replay(task_id, after)

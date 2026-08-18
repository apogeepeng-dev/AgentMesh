"""AgentService 桥接（对应 tarko `AgentSession` / agent-server-next services）。

职责：把 server 层的 Task 转换成一次 Runtime Agent 运行，在后台跑，
并把事件流一分为二：durable 事件落库（供回放）、全部事件推入实时队列（供 SSE）。
AgentSession 是"会话包装器"（§8.2），Agent 本身不持有 Session。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from app.dao.entities import StoredEvent, Task, TaskStatus
from app.dao.factory import DAOFactory
from app.dao.repositories import EventStore, TaskRepository
from app.observability.trace import Trace, build_trace
from app.operators.noop import NoopOperator
from app.runtime.core.agent import Agent
from app.runtime.core.execution_controller import AgentStatus
from app.runtime.event.bus import EventStreamProcessor, is_streaming_event_type
from app.runtime.event.events import BaseEvent
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.model.resolver import create_client, resolve_model
from app.runtime.operator.base import Operator
from app.runtime.tool.registry import ToolManager

DEFAULT_INSTRUCTIONS = "你是 AgentMesh 的智能助手，请根据用户目标逐步完成任务。"


def _to_task_status(status: AgentStatus) -> TaskStatus:
    """把 Runtime 的 AgentStatus 映射到 server 层的 TaskStatus。"""
    match status:
        case AgentStatus.ABORTED:
            return TaskStatus.ABORTED
        case AgentStatus.ERROR:
            return TaskStatus.ERROR
        case _:
            return TaskStatus.FINISHED


class AgentSession:
    """一次任务的会话包装器：构建 Agent → 后台 run → 事件落库 + 推流。"""

    def __init__(
        self,
        task: Task,
        agent: Agent,
        task_repo: TaskRepository,
        event_store: EventStore,
    ) -> None:
        self.task = task
        self.agent = agent
        self.task_repo = task_repo
        self.event_store = event_store
        self.queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self._inbound: asyncio.Queue[BaseEvent | None] = asyncio.Queue()
        self._seq = 0

    def start(self) -> None:
        """在事件循环中后台启动运行（非阻塞）。"""
        asyncio.create_task(self._run())

    async def _run(self) -> None:
        # 同步事件回调 → 异步队列（订阅回调是同步的，持久化/推流是异步的）
        unsubscribe = self.agent.event_stream.subscribe(self._enqueue)
        drain = asyncio.create_task(self._drain())
        try:
            await self.agent.run(self.task.goal)
        except Exception:
            # agent.run 内部已把异常记录进 controller 并置 ERROR 后 re-raise；
            # 这里吞掉，只负责把任务状态落库，避免后台任务产生未捕获异常告警。
            pass
        finally:
            unsubscribe()
            await self._inbound.put(None)
            await drain
            status = _to_task_status(self.agent.controller.status)
            await self.task_repo.update_status(self.task.id, status)
            await self.queue.put(None)

    def _enqueue(self, event: BaseEvent) -> None:
        self._inbound.put_nowait(event)

    async def _drain(self) -> None:
        while True:
            event = await self._inbound.get()
            if event is None:
                return
            self._seq += 1
            seq = self._seq
            payload: dict[str, Any] = {
                "id": event.id,
                "type": event.type.value,
                "data": event.data,
                "seq": seq,
                "timestamp": event.timestamp,
            }
            await self.queue.put(payload)
            if not is_streaming_event_type(event.type):
                await self.event_store.append(
                    StoredEvent(
                        id=event.id,
                        task_id=self.task.id,
                        type=event.type.value,
                        data=event.data,
                        seq=seq,
                        timestamp=event.timestamp,
                    )
                )


class AgentService:
    """Task → Runtime Agent 的桥接层。"""

    def __init__(
        self,
        dao_factory: DAOFactory,
        client_factory: Callable[[AgentModel], ModelClient] = create_client,
        operator_factory: Callable[[], Operator] = NoopOperator,
        instructions: str = DEFAULT_INSTRUCTIONS,
    ) -> None:
        self.dao = dao_factory
        self._client_factory = client_factory
        self._operator_factory = operator_factory
        self.instructions = instructions
        self._sessions: dict[str, AgentSession] = {}

    async def create_task(
        self, goal: str, model_id: str = "deepseek-chat", session_id: str | None = None
    ) -> Task:
        task = Task(goal=goal, model_id=model_id, session_id=session_id)
        await self.dao.task_repository().create(task)
        return task

    async def get_task(self, task_id: str) -> Task | None:
        return await self.dao.task_repository().get(task_id)

    async def list_tasks(self, session_id: str | None = None) -> list[Task]:
        return await self.dao.task_repository().list(session_id)

    async def run_task(self, task_id: str) -> Task:
        task = await self.dao.task_repository().get(task_id)
        if task is None:
            raise KeyError(f"任务不存在: {task_id}")
        agent = self._build_agent(task)
        session = AgentSession(
            task, agent, self.dao.task_repository(), self.dao.event_store()
        )
        self._sessions[task_id] = session
        await self.dao.task_repository().update_status(task_id, TaskStatus.RUNNING)
        session.start()
        return task

    def get_queue(self, task_id: str) -> asyncio.Queue[dict[str, Any] | None]:
        session = self._sessions.get(task_id)
        if session is None:
            raise KeyError(f"任务尚未运行: {task_id}")
        return session.queue

    async def replay(self, task_id: str, after_seq: int = 0) -> list[StoredEvent]:
        return await self.dao.event_store().get_events(task_id, after_seq)

    async def get_trace(self, task_id: str) -> Trace | None:
        """把某任务的持久化事件聚合成结构化 Trace（§14）。"""
        task = await self.dao.task_repository().get(task_id)
        if task is None:
            return None
        events = await self.dao.event_store().get_events(task_id)
        return build_trace(task_id, events, model_id=task.model_id)

    def _build_agent(self, task: Task) -> Agent:
        model = resolve_model(task.model_id)
        client = self._client_factory(model)
        return Agent(
            instructions=self.instructions,
            model=model,
            client=client,
            tool_manager=ToolManager(),
            operator=self._operator_factory(),
            event_stream=EventStreamProcessor(),
        )

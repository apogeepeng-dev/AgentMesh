"""AgentRuntime + 节点薄壳（对应 PROJECT_PLAN §6.4）。

LangGraph 节点只关心"这个 Agent 完成后往 state 写什么"；
Agent 内部事件通过全局 EventBus 统一对外流式输出（执行层与编排层解耦）。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.model.client import ModelClient
from app.runtime.model.resolver import resolve_model
from app.runtime.operator.base import Operator
from app.runtime.tool.registry import ToolManager
from app.workflows.state import WorkflowState


class AgentRuntime:
    """多 Agent 的运行时工厂：按 agent_type 建 Runtime Agent，共享一个全局事件总线。"""

    def __init__(
        self,
        client_factory: Callable[[str], ModelClient],
        operator_factory: Callable[[], Operator],
        global_bus: EventStreamProcessor | None = None,
        model_id: str = "deepseek-chat",
    ) -> None:
        self._client_factory = client_factory
        self._operator_factory = operator_factory
        self.global_bus = global_bus or EventStreamProcessor()
        self._model = resolve_model(model_id)

    def create_agent(self, agent_type: str) -> Agent:
        client = self._client_factory(agent_type)
        return Agent(
            instructions=f"你是 {agent_type} Agent，请完成分配给它的子任务。",
            model=self._model,
            client=client,
            tool_manager=ToolManager(),
            operator=self._operator_factory(),
            event_stream=EventStreamProcessor(),
        )


def wrap_agent(
    runtime: AgentRuntime, agent_type: str
) -> Callable[[WorkflowState], Awaitable[dict[str, Any]]]:
    """节点薄壳：跑一个 Runtime Agent，事件桥接到全局流，结果写回 state。"""

    async def node(state: WorkflowState) -> dict[str, Any]:
        agent = runtime.create_agent(agent_type)
        unsubscribe = agent.event_stream.subscribe(runtime.global_bus.send_event)
        try:
            result = await agent.run(state.get("goal", ""))
        finally:
            unsubscribe()
        return {f"{agent_type}_result": result}

    return node

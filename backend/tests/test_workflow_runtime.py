"""AgentRuntime + wrap_agent 节点薄壳单测：写结果 + 事件桥接。"""

from __future__ import annotations

import json
from typing import Any

from app.runtime.event.events import EventType
from app.runtime.model.client import ModelClient
from app.runtime.operator.base import Action, ActionResult, Observation, Operator
from app.workflows.runtime import AgentRuntime, wrap_agent


class MockClient(ModelClient):
    """返回固定 finished 答案的 mock 模型。"""

    def __init__(self, answer: str) -> None:
        self._answer = answer

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"action_type": "finished", "answer": self._answer}
                        )
                    },
                    "finish_reason": "stop",
                }
            ]
        }


class MockOperator(Operator):
    name = "mock"

    async def observe(self) -> Observation:
        return Observation(type="text", content="")

    async def execute(self, action: Action) -> ActionResult:
        return ActionResult(success=True)


async def test_wrap_agent_writes_result_and_bridges_events() -> None:
    runtime = AgentRuntime(
        client_factory=lambda agent_type: MockClient(f"{agent_type} 完成"),
        operator_factory=MockOperator,
    )
    node = wrap_agent(runtime, "planner")

    result = await node({"goal": "拆解任务"})

    assert result == {"planner_result": "planner 完成"}

    # 事件已桥接到全局总线
    types = [e.type for e in runtime.global_bus.get_events()]
    assert EventType.AGENT_RUN_START in types
    assert EventType.FINAL_ANSWER in types


async def test_create_agent_uses_agent_type() -> None:
    runtime = AgentRuntime(
        client_factory=lambda agent_type: MockClient(agent_type),
        operator_factory=MockOperator,
    )
    agent = runtime.create_agent("research")
    final = await agent.run("查资料")
    assert final == "research"

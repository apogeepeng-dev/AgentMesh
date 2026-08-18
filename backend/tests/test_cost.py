"""CostCalculator 单测 + Agent usage 事件提取。"""

from __future__ import annotations

import json
from typing import Any

from app.observability.cost import CostCalculator
from app.operators.noop import NoopOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.tool.registry import ToolManager


def test_cost_calculator_known_model() -> None:
    calc = CostCalculator()
    cost = calc.cost("deepseek-chat", prompt_tokens=1_000_000, completion_tokens=0)
    assert cost == 0.14


def test_cost_unknown_model_is_zero() -> None:
    calc = CostCalculator()
    assert calc.cost("unknown-model", 1000, 1000) == 0.0


class UsageClient(ModelClient):
    """返回带 usage 的 finished 响应。"""

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps({"action_type": "finished", "answer": "ok"})
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        }


async def test_agent_records_usage_in_event() -> None:
    agent = Agent(
        instructions="你是助手",
        model=AgentModel(id="deepseek-chat", provider="deepseek"),
        client=UsageClient(),
        tool_manager=ToolManager(),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
    )

    await agent.run("hi")

    assistant_events = agent.event_stream.get_events_by_type(EventType.ASSISTANT_MESSAGE)
    assert assistant_events[-1].data["usage"]["prompt_tokens"] == 100

"""Agent 主循环单测：工具调用 / GUI 动作 / finished / 迭代上限，用 mock 模型跑通。"""

from __future__ import annotations

import json
from typing import Any

from app.runtime.core.agent import Agent
from app.runtime.core.execution_controller import AgentStatus
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.operator.base import Action, ActionResult, Observation, Operator
from app.runtime.tool.base import Tool
from app.runtime.tool.registry import ToolManager


class MockModelClient(ModelClient):
    """按脚本顺序返回响应的 mock 模型客户端。"""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses
        self.calls: list[dict[str, Any]] = []

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(request)
        if not self.responses:
            raise RuntimeError("MockModelClient: no more responses")
        return self.responses.pop(0)


class MockOperator(Operator):
    """记录 observe/execute 调用的 mock 执行环境。"""

    name = "mock"

    def __init__(self) -> None:
        self.actions: list[Action] = []

    async def observe(self) -> Observation:
        return Observation(type="text", content="env-state")

    async def execute(self, action: Action) -> ActionResult:
        self.actions.append(action)
        return ActionResult(success=True)


async def _echo(text: str) -> str:
    return text


def _tool_call_response() -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "echo", "arguments": '{"text": "hi"}'},
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ]
    }


def _content_response(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}


def _build_agent(client: ModelClient, operator: Operator, max_iterations: int = 10) -> Agent:
    tool_manager = ToolManager(
        [Tool(name="echo", description="回声", parameters={"type": "object"}, function=_echo)]
    )
    return Agent(
        instructions="you are a test agent",
        model=AgentModel(id="mock-model", provider="mock"),
        client=client,
        tool_manager=tool_manager,
        operator=operator,
        event_stream=EventStreamProcessor(),
        max_iterations=max_iterations,
    )


async def test_full_loop_tool_then_finish() -> None:
    client = MockModelClient(
        [
            _tool_call_response(),
            _content_response(json.dumps({"action_type": "finished", "answer": "done!"})),
        ]
    )
    operator = MockOperator()
    agent = _build_agent(client, operator)

    final = await agent.run("echo hi")

    assert final == "done!"
    assert agent.controller.status is AgentStatus.FINISHED
    # 第二次请求的历史里应包含 tool 消息（工具结果回传）
    roles = [m["role"] for m in client.calls[1]["messages"]]
    assert "tool" in roles
    # 事件流里应有 TOOL_CALL / TOOL_RESULT / FINAL_ANSWER
    assert len(agent.event_stream.get_events_by_type(EventType.TOOL_RESULT)) == 1
    assert len(agent.event_stream.get_events_by_type(EventType.FINAL_ANSWER)) == 1


async def test_full_loop_gui_action_then_finish() -> None:
    client = MockModelClient(
        [
            _content_response(json.dumps({"action_type": "click", "inputs": {"x": 10}})),
            _content_response(json.dumps({"action_type": "finished", "answer": "ok"})),
        ]
    )
    operator = MockOperator()
    agent = _build_agent(client, operator)

    final = await agent.run("click the button")

    assert final == "ok"
    assert len(operator.actions) == 1
    assert operator.actions[0].type == "click"
    assert operator.actions[0].inputs == {"x": 10}


async def test_plain_text_is_finished() -> None:
    client = MockModelClient([_content_response("just a plain answer")])
    operator = MockOperator()
    agent = _build_agent(client, operator)

    final = await agent.run("say something")

    assert final == "just a plain answer"
    assert operator.actions == []


async def test_loop_respects_max_iterations() -> None:
    client = MockModelClient(
        [_content_response(json.dumps({"action_type": "click", "inputs": {}}))] * 20
    )
    operator = MockOperator()
    agent = _build_agent(client, operator, max_iterations=3)

    final = await agent.run("click forever")

    assert final == ""
    assert len(operator.actions) == 3

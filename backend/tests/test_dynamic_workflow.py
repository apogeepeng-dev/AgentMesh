"""动态编排测试：supervisor 解析、replan 闭环、硬上限、路由。"""

from __future__ import annotations

import json
from typing import Any

from app.operators.noop import NoopOperator
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.model.client import ModelClient
from app.runtime.tool.base import Tool
from app.workflows.graph import (
    _make_supervisor_node,
    build_orchestrator,
    route_after_supervisor,
)
from app.workflows.runtime import AgentRuntime
from app.workflows.supervisor import parse_supervisor_decision


class ScriptedClient(ModelClient):
    def __init__(self, responses: list[str], calls: dict[str, int], agent_type: str) -> None:
        self.responses = responses
        self.calls = calls
        self.agent_type = agent_type

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.calls[self.agent_type] = self.calls.get(self.agent_type, 0) + 1
        index = min(self.calls[self.agent_type] - 1, len(self.responses) - 1)
        return {
            "choices": [
                {
                    "message": {"content": self.responses[index]},
                    "finish_reason": "stop",
                }
            ]
        }


class FakeProvider:
    async def generate(self, prompt: str) -> bytes:
        import io

        from PIL import Image

        image = Image.new("RGB", (256, 256))
        image.putdata(
            [(x * 3 % 256, y * 5 % 256, (x + y) % 256) for y in range(256) for x in range(256)]
        )
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()


def _knowledge_tool() -> Tool:
    async def search(query: str = "", top_k: int = 3) -> str:
        return "未找到相关内容。"

    return Tool(
        name="knowledge_search",
        description="检索",
        parameters={"type": "object", "properties": {}},
        function=search,
    )


def test_parse_supervisor_decision_validates_steps() -> None:
    decision = parse_supervisor_decision(
        '{"action":"replan","steps":["image","image","unknown","research"],"reason":"x"}',
        available_steps={"image"},
        fallback_steps=["research"],
    )
    assert decision.action == "replan"
    assert decision.steps == ["image"]
    assert decision.degraded is False


def test_parse_supervisor_decision_falls_back() -> None:
    decision = parse_supervisor_decision(
        "not json", available_steps={"research"}, fallback_steps=["research"]
    )
    assert decision.action == "continue"
    assert decision.steps == ["research"]
    assert decision.degraded is True


def test_route_after_supervisor() -> None:
    assert route_after_supervisor({"supervisor_action": "finish"}) == "finalize"
    assert (
        route_after_supervisor(
            {"supervisor_action": "continue", "plan_steps": ["research"], "step_index": 0}
        )
        == "research"
    )
    assert (
        route_after_supervisor(
            {"supervisor_action": "continue", "plan_steps": ["research"], "step_index": 1}
        )
        == "finalize"
    )


class _FakeRuntime:
    def __init__(self, response: str) -> None:
        self.response = response
        self.event_stream = EventStreamProcessor()

    def raise_if_aborted(self) -> None:
        return None

    async def ask_model(self, *args: Any, **kwargs: Any) -> str:
        return self.response


async def test_supervisor_honors_max_replans() -> None:
    runtime = _FakeRuntime(
        json.dumps({"action": "replan", "steps": ["image"], "reason": "再试"})
    )
    node = _make_supervisor_node(
        runtime,  # type: ignore[arg-type]
        {"research", "image"},
        mode="adaptive",
        max_steps=8,
        max_replans=1,
    )
    state = {
        "goal": "x",
        "completed_steps": [{"step": "research", "result": "r", "ok": True}],
        "plan_steps": [],
        "step_index": 0,
        "replan_count": 1,
        "last_step_ok": True,
    }
    updates = await node(state)
    assert updates["supervisor_action"] == "finish"
    assert "plan_steps" not in updates


async def test_supervisor_replans_when_under_limit() -> None:
    runtime = _FakeRuntime(
        json.dumps({"action": "replan", "steps": ["image"], "reason": "再试"})
    )
    node = _make_supervisor_node(
        runtime,  # type: ignore[arg-type]
        {"research", "image"},
        mode="adaptive",
        max_steps=8,
        max_replans=2,
    )
    state = {
        "goal": "x",
        "completed_steps": [{"step": "research", "result": "r", "ok": True}],
        "plan_steps": [],
        "step_index": 0,
        "replan_count": 0,
        "last_step_ok": True,
    }
    updates = await node(state)
    assert updates["supervisor_action"] == "replan"
    assert updates["plan_steps"] == ["image"]
    assert updates["replan_count"] == 1


async def test_dynamic_workflow_replans_after_research_then_finishes() -> None:
    calls: dict[str, int] = {}
    scripts = {
        "research": [json.dumps({"action_type": "finished", "answer": "未找到相关资料"})],
        "supervisor": [
            json.dumps(
                {"action": "replan", "steps": ["image"], "reason": "改为生成图片"}
            ),
            json.dumps({"action": "finish", "reason": "已完成"}),
        ],
        "image": [
            json.dumps(
                {"action_type": "generate_image", "inputs": {"prompt": "a cat"}}
            ),
            json.dumps({"action_type": "finished", "answer": "图片已生成"}),
        ],
    }

    def make_client(agent_type: str) -> ScriptedClient:
        return ScriptedClient(scripts.get(agent_type, ["done"]), calls, agent_type)

    tools = {"knowledge_search": _knowledge_tool()}
    runtime = AgentRuntime(
        client_factory=make_client,
        event_stream=EventStreamProcessor(),
        tool_provider=tools.get,
        operator_factory=NoopOperator,
        image_provider_factory=FakeProvider,
        model_id="deepseek-chat",
    )
    graph = build_orchestrator(
        runtime,
        available_steps={"research", "image"},
        preset_plan=["research"],
        dynamic="adaptive",
        max_steps=5,
        max_replans=2,
    )
    state = await graph.ainvoke(
        {"goal": "查资料并画图", "plan_steps": ["research"]},
        config={"configurable": {"thread_id": "dynamic-test"}},
    )

    assert state["supervisor_action"] == "finish"
    assert [item["step"] for item in state["completed_steps"]] == ["research", "image"]
    assert calls["supervisor"] == 2
    decisions = [
        event.data
        for event in runtime.event_stream.get_events_by_type(EventType.PLAN_UPDATE)
        if event.data.get("event") == "supervisor_decision"
    ]
    assert decisions[0]["action"] == "replan"
    assert decisions[-1]["action"] == "finish"
    assert state["final_result"]

"""orchestrator 图集成测试：图跑通 Planner→…→Final + refine 上限 + 事件桥接。"""

from __future__ import annotations

import json
from typing import Any

from app.runtime.model.client import ModelClient
from app.runtime.operator.base import Action, ActionResult, Observation, Operator
from app.workflows.graph import build_orchestrator
from app.workflows.runtime import AgentRuntime


class MockClient(ModelClient):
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


class CountingFactory:
    """按 agent_type 返回固定答案，并统计每个 agent 被创建的次数。"""

    def __init__(self, answers: dict[str, str]) -> None:
        self.answers = answers
        self.calls: dict[str, int] = {}

    def __call__(self, agent_type: str) -> ModelClient:
        self.calls[agent_type] = self.calls.get(agent_type, 0) + 1
        return MockClient(self.answers[agent_type])


def _runtime(factory: CountingFactory) -> AgentRuntime:
    return AgentRuntime(client_factory=factory, operator_factory=MockOperator)


async def test_graph_finishes_when_critic_passes() -> None:
    factory = CountingFactory(
        {"planner": "plan: 画一张猫的图片", "image": "图片已生成", "critic": "pass"}
    )
    graph = build_orchestrator(_runtime(factory))

    state = await graph.ainvoke({"goal": "生成图片"}, config={"configurable": {"thread_id": "t1"}})

    assert state["final_result"] == "图片已生成"
    assert factory.calls["image"] == 1
    assert factory.calls["critic"] == 1


async def test_graph_refine_loop_respects_cap() -> None:
    factory = CountingFactory(
        {"planner": "plan: 画一张猫的图片", "image": "图片已生成", "critic": "reject"}
    )
    graph = build_orchestrator(_runtime(factory))

    state = await graph.ainvoke({"goal": "生成图片"}, config={"configurable": {"thread_id": "t2"}})

    # 永远 reject → 达到 refine 上限后强制 finalize，不死循环
    assert state["final_result"] == "图片已生成"
    assert factory.calls["image"] == 2  # 初始 1 次 + refine 1 次
    assert factory.calls["critic"] == 2


async def test_graph_events_bridged_to_global_bus() -> None:
    factory = CountingFactory(
        {"planner": "plan: 画图", "image": "图片", "critic": "pass"}
    )
    runtime = _runtime(factory)
    graph = build_orchestrator(runtime)

    await graph.ainvoke({"goal": "生成图片"}, config={"configurable": {"thread_id": "t3"}})

    types = [e.type.value for e in runtime.global_bus.get_events()]
    assert "final_answer" in types
    assert "agent_run_start" in types


async def test_graph_routes_to_research_for_search_goal() -> None:
    factory = CountingFactory(
        {"planner": "plan: 查资料", "research": "资料结果", "critic": "pass"}
    )
    graph = build_orchestrator(_runtime(factory))

    state = await graph.ainvoke({"goal": "搜索信息"}, config={"configurable": {"thread_id": "t4"}})

    assert state["final_result"] == "资料结果"
    assert factory.calls.get("research") == 1
    assert "image" not in factory.calls

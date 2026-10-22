"""orchestrator 图集成测试：计划路由 / critic 契约 / refine 注入 / 中止穿透。"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.runtime.event.bus import EventStreamProcessor
from app.runtime.model.client import ModelClient
from app.runtime.operator.base import Action, ActionResult, Observation
from app.runtime.operator.base import Operator as BaseOperator
from app.workflows.graph import MAX_REFINE_ROUNDS, build_orchestrator, parse_plan
from app.workflows.runtime import AgentRuntime, WorkflowAborted


class ScriptedClient(ModelClient):
    """按 agent 类型返回脚本化响应。

    agent 类型由 ``client_factory(agent_type)`` 传入并记住——
    **不要**靠系统提示词去猜：refine 时 image 的提示词里会追加"上一轮评审意见"，
    按关键词猜会把 image 误判成 critic（我第一版就这么错了）。
    """

    def __init__(self, script: dict[str, list[str]], agent_type: str) -> None:
        self._script = script
        self._agent_type = agent_type
        self.calls = 0

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        responses = self._script.get(self._agent_type) or [""]
        index = min(self.calls - 1, len(responses) - 1)
        return {
            "choices": [
                {
                    "message": {"content": responses[index]},
                    "finish_reason": "stop",
                }
            ]
        }


def runs_of(runtime: AgentRuntime, agent_type: str) -> int:
    """某个 agent 被创建/执行了几次。"""
    return sum(
        1 for agent in runtime.agents
        if getattr(agent.client, "_agent_type", None) == agent_type
    )


def calls_of(runtime: AgentRuntime, agent_type: str) -> list[int]:
    """某个 agent 每次运行内的模型调用次数。"""
    return [
        agent.client.calls  # type: ignore[attr-defined]
        for agent in runtime.agents
        if getattr(agent.client, "_agent_type", None) == agent_type
    ]


class MockOperator(BaseOperator):
    name = "mock"

    async def observe(self) -> Observation:
        return Observation(type="text", content="")

    async def execute(self, action: Action) -> ActionResult:
        return ActionResult(success=True)


class FakeImageProvider:
    """假生图后端：返回可识别的字节，便于断言 image_bytes 进了 state。"""

    async def generate(self, prompt: str) -> bytes:
        return b"\x89PNG_fake"


def _plan(steps: list[str], reason: str = "test") -> str:
    return json.dumps({"steps": steps, "reason": reason})


def _verdict(passed: bool, suggestions: str = "") -> str:
    return json.dumps({"passed": passed, "score": 0.9 if passed else 0.2,
                       "suggestions": suggestions})


def _runtime(
    script: dict[str, list[str]],
    *,
    stream: EventStreamProcessor | None = None,
    tools: dict[str, Any] | None = None,
    on_agent_created: Any = None,
) -> AgentRuntime:
    return AgentRuntime(
        client_factory=lambda agent_type: ScriptedClient(script, agent_type),
        event_stream=stream or EventStreamProcessor(),
        tool_provider=(lambda name: (tools or {}).get(name)),
        operator_factory=MockOperator,
        image_provider_factory=lambda: FakeImageProvider(),
        on_agent_created=on_agent_created,
    )


def _graph(runtime: AgentRuntime, available: set[str] | None = None) -> Any:
    return build_orchestrator(
        runtime, available_steps=available if available is not None else {"image", "research"}
    )


async def _run(graph: Any, goal: str, thread: str) -> dict[str, Any]:
    return await graph.ainvoke(
        {"goal": goal}, config={"configurable": {"thread_id": thread}}
    )


# ---------------- 计划解析（纯函数，无需跑图） ----------------


def test_parse_plan_filters_unavailable_and_records_dropped() -> None:
    plan = parse_plan(
        _plan(["research", "image"]), goal="g", available_steps={"image"}
    )

    assert plan.steps == ["image"]
    assert any("research" in item for item in plan.dropped)
    assert plan.degraded is False


def test_parse_plan_dedupes_and_keeps_order() -> None:
    plan = parse_plan(
        _plan(["image", "image", "research"]), goal="g",
        available_steps={"image", "research"},
    )
    assert plan.steps == ["image", "research"]


def test_parse_plan_falls_back_to_keywords_when_unparseable() -> None:
    plan = parse_plan("plan: 帮我画一张猫", goal="生成图片", available_steps={"image"})

    assert plan.degraded is True
    assert plan.steps == ["image"]
    assert "关键词" in plan.reason


def test_parse_plan_empty_steps_is_direct() -> None:
    plan = parse_plan(_plan([]), goal="今天几号", available_steps={"image"})
    assert plan.steps == []
    assert plan.degraded is False


def test_parse_plan_ignores_unknown_steps() -> None:
    plan = parse_plan(_plan(["research", "hack"]), goal="g", available_steps={"research"})
    assert plan.steps == ["research"]
    assert "hack" in plan.dropped


# ---------------- critic 契约（修掉的原 bug） ----------------


async def test_critic_pass_ends_after_one_image() -> None:
    script = {
        "planner": [_plan(["image"])],
        "image": [json.dumps({"action_type": "generate_image", "inputs": {"prompt": "cat"}}),
                  json.dumps({"action_type": "finished", "answer": "图片已生成"})],
        "critic": [_verdict(True)],
    }
    runtime = _runtime(script)
    state = await _run(_graph(runtime), "画一张猫", "t-pass")

    assert state["critic_passed"] is True
    assert state["final_result"] == "图片已生成"
    assert state["image_bytes"] is not None
    assert runs_of(runtime, "image") == 1  # 通过 → 不生第二次
    assert calls_of(runtime, "image") == [2]  # 生成动作 + 收尾
    assert runs_of(runtime, "critic") == 1


async def test_critic_json_contract_mismatch_was_the_bug() -> None:
    """旧实现判 `critic_result == "pass"`，而 critic 输出 JSON → 永远为假。

    现在解析 JSON；并且**未通过**时必须 refine，而不是直接结束。
    """
    script = {
        "planner": [_plan(["image"])],
        "image": [json.dumps({"action_type": "generate_image", "inputs": {"prompt": "cat"}}),
                  json.dumps({"action_type": "finished", "answer": "图片已生成"})],
        "critic": [_verdict(False, "主体太小")],
    }
    runtime = _runtime(script)
    state = await _run(_graph(runtime), "画一张猫", "t-fail")

    assert state["critic_passed"] is False
    assert state["retry_count"] >= 1
    assert state["critic_suggestions"] == "主体太小"


async def test_refine_loop_respects_cap() -> None:
    script = {
        "planner": [_plan(["image"])],
        "image": [json.dumps({"action_type": "generate_image", "inputs": {"prompt": "cat"}}),
                  json.dumps({"action_type": "finished", "answer": "图片已生成"})],
        "critic": [_verdict(False, "再改改")],
    }
    runtime = _runtime(script)
    state = await _run(_graph(runtime), "画一张猫", "t-cap")

    # 永远不通过 → 达上限后强制 finalize，不死循环
    assert state["retry_count"] == MAX_REFINE_ROUNDS
    assert state["final_result"] == "图片已生成"
    # 初始 1 次 + refine (MAX_REFINE_ROUNDS-1) 次
    assert runs_of(runtime, "image") == MAX_REFINE_ROUNDS


async def test_unparseable_critic_output_is_treated_as_fail() -> None:
    """解析不了就保守拒绝（靠上限兜底），而不是当成"通过"。"""
    script = {
        "planner": [_plan(["image"])],
        "image": [json.dumps({"action_type": "generate_image", "inputs": {"prompt": "cat"}}),
                  json.dumps({"action_type": "finished", "answer": "图片已生成"})],
        "critic": ["看起来还行"],
    }
    runtime = _runtime(script)
    state = await _run(_graph(runtime), "画一张猫", "t-unparseable")

    assert state["critic_passed"] is False


# ---------------- refine 注入 ----------------


async def test_refine_passes_suggestions_into_next_image_prompt() -> None:
    """refine 不能是"同 prompt 重抽一次"：建议必须进下一轮提示词。"""
    captured: list[str] = []

    def record(agent: Any) -> None:
        if "图像生成" in agent.instructions:
            captured.append(agent.instructions)

    script = {
        "planner": [_plan(["image"])],
        "image": [json.dumps({"action_type": "generate_image", "inputs": {"prompt": "cat"}}),
                  json.dumps({"action_type": "finished", "answer": "图片已生成"})],
        "critic": [_verdict(False, "把主体放大")],
    }
    runtime = _runtime(script, on_agent_created=record)
    await _run(_graph(runtime), "画一张猫", "t-refine")

    assert len(captured) >= 2, "至少两轮 image（初始 + refine）"
    assert "把主体放大" not in captured[0]
    assert "把主体放大" in captured[1]


# ---------------- 计划驱动路由 ----------------


async def test_plan_routes_to_research_only() -> None:
    from app.runtime.tool.base import Tool

    async def search(query: str) -> str:  # pragma: no cover
        return "资料"

    tool = Tool(name="knowledge_search", description="", parameters={}, function=search)
    script = {
        "planner": [_plan(["research"])],
        "research": [json.dumps({"action_type": "finished", "answer": "资料结果"})],
    }
    runtime = _runtime(script, tools={"knowledge_search": tool})
    state = await _run(_graph(runtime, {"research"}), "查一下报销政策", "t-research")

    assert state["final_result"] == "资料结果"
    assert runs_of(runtime, "research") == 1
    assert runs_of(runtime, "image") == 0


async def test_empty_plan_answers_directly() -> None:
    script = {
        "planner": [_plan([])],
        "direct": [json.dumps({"action_type": "finished", "answer": "今天是周四"})],
    }
    runtime = _runtime(script)
    state = await _run(_graph(runtime), "今天周几", "t-direct")

    assert state["final_result"] == "今天是周四"
    assert runs_of(runtime, "direct") == 1


async def test_degraded_plan_is_recorded() -> None:
    script = {
        "planner": ["我想想…画个猫吧"],  # 非 JSON → 关键词兜底
        "image": [json.dumps({"action_type": "generate_image", "inputs": {"prompt": "cat"}}),
                  json.dumps({"action_type": "finished", "answer": "图片已生成"})],
        "critic": [_verdict(True)],
    }
    runtime = _runtime(script)
    state = await _run(_graph(runtime), "画一张猫", "t-degraded")

    assert state["plan_degraded"] is True
    assert state["final_result"] == "图片已生成"


# ---------------- 共享事件流 + 中止 ----------------


async def test_all_nodes_write_to_the_same_stream() -> None:
    stream = EventStreamProcessor()
    script = {
        "planner": [_plan(["image"])],
        "image": [json.dumps({"action_type": "generate_image", "inputs": {"prompt": "cat"}}),
                  json.dumps({"action_type": "finished", "answer": "图片已生成"})],
        "critic": [_verdict(True)],
    }
    runtime = _runtime(script, stream=stream)
    await _run(_graph(runtime), "画一张猫", "t-stream")

    types = [event.type.value for event in stream.get_events()]
    # planner / image / critic 三个节点的运行事件都在同一条流里
    assert types.count("agent_run_start") == 3
    assert types.count("agent_run_end") == 3


async def test_abort_inside_node_raises_workflow_aborted() -> None:
    runtime = _runtime({"planner": [_plan(["image"])]})
    runtime.abort()

    with pytest.raises(WorkflowAborted):
        await _run(_graph(runtime), "画一张猫", "t-abort")

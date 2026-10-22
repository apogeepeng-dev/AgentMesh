"""AgentRuntime + wrap_agent 节点薄壳单测：共享事件流 + 声明式装配 + 中止穿透。"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.model.client import ModelClient
from app.runtime.operator.base import Action, ActionResult, Observation, Operator
from app.workflows.agents import AgentSpec, OperatorKind, default_specs
from app.workflows.runtime import AgentRuntime, WorkflowAborted, wrap_agent


class MockClient(ModelClient):
    """返回固定 finished 答案的 mock 模型。"""

    def __init__(self, answer: str) -> None:
        self._answer = answer
        self.requests: list[dict[str, Any]] = []

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.requests.append(request)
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


def _runtime(**kwargs: Any) -> AgentRuntime:
    stream = kwargs.pop("event_stream", EventStreamProcessor())
    return AgentRuntime(
        client_factory=lambda agent_type: MockClient(f"{agent_type} 完成"),
        event_stream=stream,
        operator_factory=MockOperator,
        **kwargs,
    )


# ---------------- 节点行为 ----------------


async def test_wrap_agent_writes_result_key_from_spec() -> None:
    runtime = _runtime()
    node = wrap_agent(runtime, "planner")

    updates = await node({"goal": "拆解任务"})

    # 结果键来自 spec，而不是硬编码 f"{agent_type}_result"
    assert updates["planner_result"] == "planner 完成"


async def test_wrap_agent_shares_one_event_stream() -> None:
    """★ 核心不变式：所有节点 agent 共用调用方注入的那一条流。

    旧实现每个节点 new 一个 EventStreamProcessor 再往 global_bus 转发，
    产品链路里 AgentSession 订阅的是别处 → 前端看不到多 agent 事件。
    """
    stream = EventStreamProcessor()
    runtime = _runtime(event_stream=stream)

    await wrap_agent(runtime, "planner")({"goal": "x"})
    await wrap_agent(runtime, "research")({"goal": "x"})

    # 两次运行的事件都在**同一条**流里，且没有额外创建流
    types = [event.type for event in stream.get_events()]
    assert types.count(EventType.AGENT_RUN_START) == 2
    assert EventType.FINAL_ANSWER in types
    assert all(agent.event_stream is stream for agent in runtime.agents)


async def test_create_agent_uses_agent_type_for_client() -> None:
    runtime = _runtime()
    agent = runtime.create_agent("research")

    final = await agent.run("查资料")

    assert final == "research 完成"


async def test_create_agent_applies_spec_max_iterations() -> None:
    """编排节点不该用 Agent 默认的 1000 轮：跑飞了就是烧钱。"""
    runtime = _runtime()

    planner = runtime.create_agent("planner")
    research = runtime.create_agent("research")

    assert planner.max_iterations == 2  # 规划只需 2 轮
    assert research.max_iterations == 8


def test_render_instructions_injects_critic_suggestions() -> None:
    """refine 的真实价值：建议必须进下一轮提示词，否则只是同 prompt 重抽。"""
    spec = default_specs()["image"]

    rendered = spec.render_instructions("主体太小，放大主体")

    assert "主体太小，放大主体" in rendered
    assert "上一轮评审意见" in rendered


def test_render_instructions_skips_empty_suggestions() -> None:
    spec = default_specs()["image"]
    assert "上一轮评审意见" not in spec.render_instructions("   ")


def test_render_instructions_only_for_specs_that_opt_in() -> None:
    """只有 image 需要 critic 建议；给 critic 自己塞建议是循环依赖。"""
    specs = default_specs()
    assert specs["image"].uses_critic_suggestions is True
    assert specs["critic"].uses_critic_suggestions is False
    assert "上一轮评审意见" not in specs["critic"].render_instructions("随便")


async def test_on_agent_created_callback_fires_for_every_node() -> None:
    """横切逻辑（例如 HITL 审批门）要能统一挂到每个节点 agent 上。"""
    seen: list[str] = []
    runtime = _runtime(on_agent_created=lambda agent: seen.append(agent.instructions[:12]))

    runtime.create_agent("planner")
    runtime.create_agent("research")

    assert len(seen) == 2


# ---------------- 能力与裁剪 ----------------


def test_can_run_false_when_tool_missing() -> None:
    """research 依赖 knowledge_search；没有它就判定跑不了（计划要按能力裁剪）。"""
    runtime = _runtime()
    assert runtime.can_run("planner") is True
    assert runtime.can_run("research") is False


def test_can_run_true_when_tool_provided() -> None:
    from app.runtime.tool.base import Tool

    async def search(query: str) -> str:  # pragma: no cover - 不被调用
        return ""

    tool = Tool(name="knowledge_search", description="", parameters={}, function=search)
    specs = {"research": default_specs()["research"]}
    runtime = AgentRuntime(
        client_factory=lambda agent_type: MockClient("x"),
        event_stream=EventStreamProcessor(),
        specs=specs,
        tool_provider=lambda name: tool if name == "knowledge_search" else None,
        operator_factory=MockOperator,
    )

    assert runtime.can_run("research") is True
    assert runtime.available_tools() == {"knowledge_search"}


def test_can_run_image_requires_provider() -> None:
    runtime = _runtime()
    assert runtime.can_run("image") is False


def test_unknown_agent_type_raises() -> None:
    runtime = _runtime()
    with pytest.raises(KeyError):
        runtime.create_agent("nope")


def test_image_operator_requires_provider() -> None:
    runtime = _runtime()
    with pytest.raises(RuntimeError, match="image_provider_factory"):
        runtime.create_agent("image")


def test_image_agent_built_with_provider() -> None:
    """真正装配一次：provider 注入后 image agent 可创建，且带着 critic 建议。"""
    from app.operators.image_provider import ImageProvider

    class FakeProvider(ImageProvider):
        async def generate(self, prompt: str) -> bytes:
            return b"\x89PNG fake"

    runtime = _runtime(image_provider_factory=lambda: FakeProvider())
    agent = runtime.create_agent("image", critic_suggestions="换更简洁的背景")

    assert runtime.can_run("image") is True
    assert "换更简洁的背景" in agent.instructions


# ---------------- 中止穿透 ----------------


async def test_abort_before_node_raises_workflow_aborted() -> None:
    runtime = _runtime()
    runtime.abort()

    with pytest.raises(WorkflowAborted):
        await wrap_agent(runtime, "planner")({"goal": "x"})


async def test_abort_marks_already_created_agents() -> None:
    runtime = _runtime()
    agent = runtime.create_agent("planner")

    runtime.abort()

    assert agent.controller.is_aborted is True
    assert runtime.should_abort() is True


def test_abort_is_idempotent() -> None:
    runtime = _runtime()
    assert runtime.abort() is True
    assert runtime.abort() is False


def test_custom_spec_is_honored() -> None:
    """加一个 agent = 加一条 spec，不改 runtime。"""
    specs = {"echo": AgentSpec(name="echo", instructions="只回显", result_key="echo_result")}
    runtime = AgentRuntime(
        client_factory=lambda agent_type: MockClient("ok"),
        event_stream=EventStreamProcessor(),
        specs=specs,
        operator_factory=MockOperator,
    )

    assert runtime.spec("echo").operator is OperatorKind.NOOP
    assert runtime.can_run("echo") is True

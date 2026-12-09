"""Subagent / delegation 测试：隔离上下文、事件桥、并行、上限、Lead Agent 集成。"""

from __future__ import annotations

import json
from typing import Any

from app.dao.entities import Task
from app.dao.factory import InMemoryDAOFactory
from app.operators.noop import NoopOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.subagent.runner import SubagentRunner
from app.runtime.subagent.service import DelegationService
from app.runtime.subagent.specs import SubagentSpec
from app.runtime.tool.base import Tool
from app.runtime.tool.registry import ToolManager
from app.services.agent_service import AgentService, needs_delegation
from app.workflows.runtime import AgentRuntime


def _finished(answer: str) -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "content": json.dumps({"action_type": "finished", "answer": answer})
                },
                "finish_reason": "stop",
            }
        ]
    }


def _tool_call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"call-{name}",
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ]
    }


class ScriptedClient(ModelClient):
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses
        self.calls = 0

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        index = min(self.calls, len(self.responses) - 1)
        self.calls += 1
        return self.responses[index]


async def _echo(text: str = "") -> str:
    return text


def _echo_tool() -> Tool:
    return Tool(
        name="echo",
        description="echo",
        parameters={"type": "object", "properties": {"text": {"type": "string"}}},
        function=_echo,
    )


async def test_subagent_runner_isolates_history_and_emits_events() -> None:
    parent = EventStreamProcessor()
    runner = SubagentRunner(
        parent_event_stream=parent,
        parent_task_id="task-1",
        tool_provider={"echo": _echo_tool()}.get,
        tool_names=("echo",),
        client_factory=lambda model: ScriptedClient(
            [_tool_call("echo", {"text": "hi"}), _finished("子任务完成")]
        ),
        default_model_id="deepseek-chat",
    )
    spec = SubagentSpec(
        role="general",
        description="",
        instructions="完成子任务",
        allowed_tools=("echo",),
    )

    result = await runner.run(spec, "把 hi 回显")
    assert result.ok is True
    assert result.summary == "子任务完成"
    assert result.tool_calls == 1

    # 子 Agent 的对话不能污染父流；父流只看到 subagent_* 的 SYSTEM 事件
    assert parent.get_events_by_type(EventType.ASSISTANT_MESSAGE) == []
    assert parent.get_events_by_type(EventType.TOOL_RESULT) == []
    system_events = parent.get_events_by_type(EventType.SYSTEM)
    assert any(e.data.get("event") == "subagent_started" for e in system_events)
    assert any(e.data.get("event") == "subagent_finished" for e in system_events)
    child_tool_events = [
        e
        for e in system_events
        if e.data.get("event") == "subagent_event"
        and e.data.get("child_type") == "tool_result"
    ]
    assert child_tool_events
    assert "hi" in str(child_tool_events[0].data["data"])


async def test_delegation_task_and_limits() -> None:
    parent = EventStreamProcessor()
    service = DelegationService(
        parent_event_stream=parent,
        parent_task_id="task-1",
        tool_provider=lambda name: None,
        tool_names=(),
        client_factory=lambda model: ScriptedClient([_finished("子任务完成")]),
        default_model_id="deepseek-chat",
        max_subagents=2,
        max_parallel=2,
    )
    tools = {tool.name: tool for tool in service.tools()}
    assert set(tools) == {"delegate_task", "delegate_parallel"}

    first = await tools["delegate_task"].function(role="general", prompt="任务 1")
    assert "子任务完成" in first

    second = await tools["delegate_task"].function(role="reviewer", prompt="任务 2")
    assert "子任务完成" in second

    third = await tools["delegate_task"].function(role="general", prompt="任务 3")
    assert "上限" in third


async def test_delegation_parallel_with_dependencies() -> None:
    parent = EventStreamProcessor()
    service = DelegationService(
        parent_event_stream=parent,
        parent_task_id="task-1",
        tool_provider=lambda name: None,
        tool_names=(),
        client_factory=lambda model: ScriptedClient([_finished("并行完成")]),
        default_model_id="deepseek-chat",
        max_subagents=3,
        max_parallel=3,
    )
    tools = {tool.name: tool for tool in service.tools()}
    result = await tools["delegate_parallel"].function(
        tasks=[
            {"role": "general", "prompt": "A"},
            {"role": "reviewer", "prompt": "B", "depends_on": [0]},
        ]
    )
    assert "### general" in result
    assert "### reviewer" in result
    assert result.count("并行完成") == 2

    started = [
        event
        for event in parent.get_events_by_type(EventType.SYSTEM)
        if event.data.get("event") == "subagent_started"
    ]
    assert [event.data["role"] for event in started] == ["general", "reviewer"]
    # 依赖任务的结果被拼进后一个子任务的 prompt
    assert "依赖任务结果" in started[1].data["task"]


async def test_delegation_parallel_rejects_cycle() -> None:
    service = DelegationService(
        parent_event_stream=EventStreamProcessor(),
        parent_task_id="task-1",
        tool_provider=lambda name: None,
        tool_names=(),
        client_factory=lambda model: ScriptedClient([_finished("x")]),
        default_model_id="deepseek-chat",
        max_subagents=3,
    )
    tools = {tool.name: tool for tool in service.tools()}
    result = await tools["delegate_parallel"].function(
        tasks=[
            {"role": "general", "prompt": "A", "depends_on": [1]},
            {"role": "reviewer", "prompt": "B", "depends_on": [0]},
        ]
    )
    assert "循环依赖" in result


async def test_agent_service_adds_delegation_tools() -> None:
    service = AgentService(
        InMemoryDAOFactory(),
        client_factory=lambda model: ScriptedClient([_finished("done")]),
        delegation=True,
    )
    agent = service._build_agent(Task(goal="一个复杂任务"))
    assert agent.tool_manager.get_tool("delegate_task") is not None
    assert agent.tool_manager.get_tool("delegate_parallel") is not None
    assert "Delegation" in agent.instructions
    assert "delegation" in service.capabilities()


async def _knowledge_search(query: str = "", top_k: int = 3) -> str:
    return "未找到相关内容。"


def _knowledge_tool() -> Tool:
    return Tool(
        name="knowledge_search",
        description="检索",
        parameters={"type": "object", "properties": {}},
        function=_knowledge_search,
    )


def test_workflow_runtime_adds_delegation_only_to_execution_nodes() -> None:
    stream = EventStreamProcessor()
    tools = {"knowledge_search": _knowledge_tool()}

    def make_delegation(agent_type: str, node_stream: EventStreamProcessor, _manager):
        if agent_type not in {"research", "direct"}:
            return None
        return DelegationService(
            parent_event_stream=node_stream,
            parent_task_id="task-1",
            tool_provider=tools.get,
            tool_names=tuple(tools),
            client_factory=lambda model: ScriptedClient([_finished("子任务完成")]),
            default_model_id="deepseek-chat",
        )

    runtime = AgentRuntime(
        client_factory=lambda agent_type: ScriptedClient([_finished("done")]),
        event_stream=stream,
        tool_provider=tools.get,
        operator_factory=NoopOperator,
        model_id="deepseek-chat",
        delegation_factory=make_delegation,
    )
    research = runtime.create_agent("research")
    assert research.tool_manager.get_tool("delegate_task") is not None
    assert "Delegation" in research.instructions

    planner = runtime.create_agent("planner")
    assert planner.tool_manager.get_tool("delegate_task") is None
    assert "Delegation" not in planner.instructions


def test_needs_delegation_heuristic() -> None:
    assert needs_delegation(
        "设计一个高并发订单系统，给出架构、核心代码、测试方案和风险评审。不要只给提纲"
    )
    assert needs_delegation("设计并实现一个登录系统，写测试并评审风险")
    assert not needs_delegation("现在几点")
    assert not needs_delegation("解释一下 RAG 是什么")


async def test_complex_task_is_nudged_to_delegate_before_finish() -> None:
    stream = EventStreamProcessor()
    lead_client = ScriptedClient(
        [
            _finished("直接回答"),
            _tool_call(
                "delegate_task",
                {"role": "architect", "prompt": "设计订单系统架构"},
            ),
            _finished("汇总完成"),
        ]
    )
    delegation = DelegationService(
        parent_event_stream=stream,
        parent_task_id="task-1",
        tool_provider=lambda name: None,
        tool_names=(),
        client_factory=lambda model: ScriptedClient([_finished("架构方案：分片 + 消息队列")]),
        default_model_id="deepseek-chat",
        max_subagents=2,
        require_delegation=True,
    )
    manager = ToolManager()
    for tool in delegation.tools():
        manager.add_tool(tool)
    lead = Agent(
        instructions="你是主 Agent",
        model=AgentModel(id="deepseek-chat", provider="mock"),
        client=lead_client,
        tool_manager=manager,
        operator=NoopOperator(),
        event_stream=stream,
        max_iterations=4,
        delegation_guard=delegation.should_force,
    )
    delegation.attach(lead)

    answer = await lead.run(
        "设计一个高并发订单系统，给出架构、核心代码、测试方案和风险评审"
    )
    assert answer == "汇总完成"
    assert any(
        event.data.get("event") == "delegation_required"
        for event in stream.get_events_by_type(EventType.SYSTEM)
    )
    assert any(
        event.data.get("event") == "subagent_finished"
        for event in stream.get_events_by_type(EventType.SYSTEM)
    )


async def test_lead_agent_can_delegate_then_finish() -> None:
    stream = EventStreamProcessor()
    lead_client = ScriptedClient(
        [
            _tool_call(
                "delegate_task",
                {"role": "reviewer", "prompt": "评审这个方案"},
            ),
            _finished("lead done"),
        ]
    )
    delegation = DelegationService(
        parent_event_stream=stream,
        parent_task_id="task-1",
        tool_provider=lambda name: None,
        tool_names=(),
        client_factory=lambda model: ScriptedClient([_finished("评审结论：通过")]),
        default_model_id="deepseek-chat",
        max_subagents=2,
    )
    manager = ToolManager()
    for tool in delegation.tools():
        manager.add_tool(tool)
    lead = Agent(
        instructions="你是主 Agent",
        model=AgentModel(id="deepseek-chat", provider="mock"),
        client=lead_client,
        tool_manager=manager,
        operator=NoopOperator(),
        event_stream=stream,
        max_iterations=4,
    )
    delegation.attach(lead)

    answer = await lead.run("评审这个方案")
    assert answer == "lead done"
    assert any(
        event.data.get("event") == "subagent_finished"
        for event in stream.get_events_by_type(EventType.SYSTEM)
    )
    # 子 Agent 的对话只以 subagent_event 出现，不会变成父流的 ASSISTANT_MESSAGE
    assert any(
        event.data.get("event") == "subagent_event"
        and event.data.get("child_type") == "assistant_message"
        for event in stream.get_events_by_type(EventType.SYSTEM)
    )

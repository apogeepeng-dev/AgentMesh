"""上下文压缩升级测试：LLM 摘要、工具组保护、协议感知裁剪、Agent 事件。"""

from __future__ import annotations

import json
from typing import Any

from app.dao.entities import Task
from app.dao.factory import InMemoryDAOFactory
from app.operators.noop import NoopOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.memory.compactor import SummaryCompactor
from app.runtime.memory.message_history import MessageHistory
from app.runtime.memory.token_budget import TokenBudget, message_groups
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.tool.engine import ToolCallEngineType, create_tool_call_engine
from app.runtime.tool.registry import ToolManager
from app.services.agent_service import AgentService


class SummaryClient(ModelClient):
    """对压缩请求返回摘要，对普通请求返回 finished。"""

    def __init__(self) -> None:
        self.compaction_calls = 0
        self.main_calls = 0

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        system = request["messages"][0].get("content", "")
        if "context compactor" in system:
            self.compaction_calls += 1
            return {
                "choices": [
                    {
                        "message": {
                            "content": "摘要：用户正在写报告，已确认使用中文。"
                        },
                        "finish_reason": "stop",
                    }
                ]
            }
        self.main_calls += 1
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"action_type": "finished", "answer": "完成"}
                        )
                    },
                    "finish_reason": "stop",
                }
            ]
        }


async def test_compactor_summarizes_old_groups_and_keeps_recent() -> None:
    client = SummaryClient()
    compactor = SummaryCompactor(
        client, AgentModel(id="mock", provider="mock"), max_summary_chars=500
    )
    messages = [
        {"role": "system", "content": "你是助手"},
        {"role": "user", "content": "帮我写一份报告"},
        {"role": "assistant", "content": "好的，主题是什么？"},
        {"role": "user", "content": "关于季度销售"},
        {"role": "assistant", "content": "明白，用中文还是英文？"},
        {"role": "user", "content": "中文"},
        {"role": "assistant", "content": "收到"},
        {"role": "user", "content": "现在开始写"},
    ]
    budget = TokenBudget(context_window=1000)
    result = await compactor.compact(messages, token_budget=budget)

    assert result is not None
    assert client.compaction_calls == 1
    assert "Summary of earlier conversation" in result.messages[1]["content"]
    assert "帮我写一份报告" not in str(result.messages)
    assert result.messages[-1]["content"] == "现在开始写"
    assert result.messages[0]["content"] == "你是助手"


async def test_compactor_does_not_split_tool_call_group() -> None:
    client = SummaryClient()
    compactor = SummaryCompactor(client, AgentModel(id="mock", provider="mock"))
    messages = [
        {"role": "system", "content": "sys"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "1",
                    "type": "function",
                    "function": {"name": "x", "arguments": "{}"},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "1", "content": "工具结果"},
        {"role": "user", "content": "中间问题"},
        {"role": "assistant", "content": "中间回答"},
        {"role": "user", "content": "最近的问题"},
    ]
    result = await compactor.compact(messages)
    assert result is not None
    # 整组被摘要，不会只留下 assistant 或只留下 tool
    assert all(item.get("role") != "tool" for item in result.messages)
    assert all("tool_calls" not in item for item in result.messages)


async def test_compactor_returns_none_on_model_failure() -> None:
    class FailingClient(ModelClient):
        async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
            raise RuntimeError("boom")

    compactor = SummaryCompactor(FailingClient(), AgentModel(id="mock", provider="mock"))
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "old"},
        {"role": "user", "content": "new"},
    ]
    assert await compactor.compact(messages) is None


def test_message_groups_keeps_text_protocol_tool_result_with_call() -> None:
    messages = [
        {"role": "assistant", "content": "<tool_calls>{...}</tool_calls>"},
        {"role": "user", "content": "Tool `knowledge_search` result: {...}"},
        {"role": "user", "content": "最近问题"},
    ]
    assert message_groups(messages, tool_role="user")[0] == [0, 1]


def test_token_budget_compresses_text_protocol_tool_results() -> None:
    budget = TokenBudget(context_window=100, fill_ratio=0.5)
    long_result = "Tool `knowledge_search` result: " + "x" * 1000
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": long_result},
        {"role": "user", "content": "最近问题"},
    ]
    result = budget.fit(messages, tool_role="user")
    assert result.compressed_tool_results == 1
    assert "已压缩" in result.messages[1]["content"]


def test_message_history_uses_compaction_snapshot() -> None:
    stream = EventStreamProcessor()
    stream.create_event(EventType.USER_MESSAGE, {"content": "旧问题"})
    stream.create_event(EventType.ASSISTANT_MESSAGE, {"content": "旧回答"})
    stream.create_event(
        EventType.SYSTEM,
        {
            "event": "context_compacted",
            "summary": "摘要",
            "messages": [{"role": "user", "content": "保留的近期问题"}],
        },
    )
    stream.create_event(EventType.USER_MESSAGE, {"content": "压缩后的新问题"})

    history = MessageHistory(stream)
    engine = create_tool_call_engine(ToolCallEngineType.NATIVE)
    messages = history.to_message_history(engine, "系统提示")

    assert messages[0] == {"role": "system", "content": "系统提示"}
    assert any(message.get("content") == "保留的近期问题" for message in messages)
    assert all("旧问题" not in str(message) for message in messages)
    assert messages[-1]["content"] == "压缩后的新问题"


def test_agent_service_applies_context_window_override() -> None:
    service = AgentService(
        InMemoryDAOFactory(),
        context_compaction=True,
        context_window_override=1200,
    )
    agent = service._build_agent(Task(goal="普通问题"))
    assert agent.token_budget.context_window == 1200
    assert agent.compactor is not None


async def test_agent_emits_context_compacted_event() -> None:
    client = SummaryClient()
    stream = EventStreamProcessor()
    # 预置一段很长的旧历史，触发摘要压缩
    for index in range(4):
        stream.create_event(
            EventType.USER_MESSAGE, {"content": f"旧问题 {index} " + "a" * 300}
        )
        stream.create_event(
            EventType.ASSISTANT_MESSAGE, {"content": f"旧回答 {index} " + "b" * 300}
        )

    agent = Agent(
        instructions="你是测试 Agent",
        model=AgentModel(id="mock", provider="mock"),
        client=client,
        tool_manager=ToolManager(),
        operator=NoopOperator(),
        event_stream=stream,
        token_budget=TokenBudget(context_window=200, fill_ratio=0.75),
        enable_summary_compaction=True,
        compaction_max_chars=200,
    )
    answer = await agent.run("现在的新问题")
    assert answer == "完成"
    assert client.compaction_calls == 1
    assert stream.get_events_by_type(EventType.SYSTEM)
    assert any(
        event.data.get("event") == "context_compacted"
        for event in stream.get_events_by_type(EventType.SYSTEM)
    )

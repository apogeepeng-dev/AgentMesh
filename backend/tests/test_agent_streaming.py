"""Agent 流式主路径端到端单测（mock 流式客户端，不碰真实网络）。

验证「一条代码路径同时服务流式与非流式后端」这件事真的成立：
默认 mock 客户端只实现 ``chat``，也要走完整的流式解析链路。
"""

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

_STREAMING_TYPES = (
    EventType.ASSISTANT_STREAMING_MESSAGE,
    EventType.ASSISTANT_STREAMING_THINKING_MESSAGE,
    EventType.ASSISTANT_STREAMING_TOOL_CALL,
)


class StreamingMockClient(ModelClient):
    """按脚本逐片返回 chunk 的流式客户端。"""

    supports_streaming = True

    def __init__(self, rounds: list[list[dict[str, Any]]]) -> None:
        self._rounds = rounds
        self.requests: list[dict[str, Any]] = []

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
        raise AssertionError("流式路径不应调用 chat()")

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        self.requests.append(request)
        for chunk in self._rounds.pop(0):
            yield chunk


class ChatOnlyClient(ModelClient):
    """只实现 chat 的客户端：验证退化路径也走流式链路。"""

    def __init__(self, content: str) -> None:
        self._content = content
        self.requests: list[dict[str, Any]] = []

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.requests.append(request)
        return {
            "choices": [
                {"message": {"content": self._content}, "finish_reason": "stop"}
            ]
        }


class MockOperator(Operator):
    name = "mock"

    def __init__(self) -> None:
        self.actions: list[Action] = []

    async def observe(self) -> Observation:
        return Observation(type="text", content="state")

    async def execute(self, action: Action) -> ActionResult:
        self.actions.append(action)
        return ActionResult(success=True)


async def _echo(text: str) -> str:
    return text


def _content(text: str, finish_reason: str | None = None) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": finish_reason}]}


def _tool_call_fragments() -> list[dict[str, Any]]:
    return [
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "function": {"name": "echo", "arguments": '{"text":'},
                            }
                        ]
                    },
                }
            ]
        },
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [{"index": 0, "function": {"arguments": '"hi"}'}}]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        },
    ]


def _finished_chunks(answer: str) -> list[dict[str, Any]]:
    payload = json.dumps({"action_type": "finished", "answer": answer})
    return [
        _content(payload[:10]),
        _content(payload[10:]),
        _content("", "stop"),
    ]


def _build_agent(client: ModelClient, **kwargs: Any) -> Agent:
    manager = ToolManager(
        [Tool(name="echo", description="回声", parameters={"type": "object"}, function=_echo)]
    )
    return Agent(
        instructions="test",
        model=AgentModel(id="mock", provider="mock"),
        client=client,
        tool_manager=manager,
        operator=MockOperator(),
        event_stream=EventStreamProcessor(),
        **kwargs,
    )


# ---------------- 流式主路径 ----------------


async def test_agent_emits_streaming_events_then_durable_message() -> None:
    client = StreamingMockClient([_finished_chunks("流式完成")])
    agent = _build_agent(client)

    final = await agent.run("go")

    assert final == "流式完成"
    assert agent.controller.status is AgentStatus.FINISHED

    streaming = agent.event_stream.get_events_by_type(EventType.ASSISTANT_STREAMING_MESSAGE)
    assert [e.data["content"] for e in streaming] == [
        json.dumps({"action_type": "finished", "answer": "流式完成"})[:10],
        json.dumps({"action_type": "finished", "answer": "流式完成"})[10:],
    ]

    # 落定的 durable 消息带完整正文，且与流式增量同一 message_id
    durable = agent.event_stream.get_events_by_type(EventType.ASSISTANT_MESSAGE)[-1]
    assert durable.data["content"] == json.dumps(
        {"action_type": "finished", "answer": "流式完成"}
    )
    assert durable.data["message_id"]
    assert {e.data["message_id"] for e in streaming} == {durable.data["message_id"]}


async def test_assistant_message_carries_ttft_ttlt_and_streamed_flag() -> None:
    client = StreamingMockClient([_finished_chunks("ok")])
    agent = _build_agent(client)

    await agent.run("go")

    durable = agent.event_stream.get_events_by_type(EventType.ASSISTANT_MESSAGE)[-1]
    assert durable.data["streamed"] is True
    assert durable.data["chunk_count"] == 3
    assert durable.data["ttft_ms"] is not None
    assert durable.data["ttlt_ms"] is not None
    # TTFT 是"首个 chunk 到达"，必然不晚于整段耗时
    assert durable.data["ttft_ms"] <= durable.data["ttlt_ms"]


async def test_chat_only_client_flows_through_streaming_path() -> None:
    """只实现 chat 的客户端（含全部既有测试替身）也走流式链路，只是标记为非真流式。"""
    client = ChatOnlyClient(json.dumps({"action_type": "finished", "answer": "退化"}))
    agent = _build_agent(client)

    final = await agent.run("go")

    assert final == "退化"
    # 退化实现只产出一个 chunk，因此流式事件仍会发出（内容可增量渲染）
    streaming = agent.event_stream.get_events_by_type(EventType.ASSISTANT_STREAMING_MESSAGE)
    assert len(streaming) == 1
    durable = agent.event_stream.get_events_by_type(EventType.ASSISTANT_MESSAGE)[-1]
    # 但必须诚实标记 streamed=False：此时 ttft_ms 是整段响应耗时，不是首字延迟
    assert durable.data["streamed"] is False
    assert durable.data["chunk_count"] == 1


async def test_stream_false_disables_streaming_events() -> None:
    client = ChatOnlyClient(json.dumps({"action_type": "finished", "answer": "无流"}))
    agent = _build_agent(client, stream=False)

    final = await agent.run("go")

    assert final == "无流"
    for event_type in _STREAMING_TYPES:
        assert agent.event_stream.get_events_by_type(event_type) == []
    durable = agent.event_stream.get_events_by_type(EventType.ASSISTANT_MESSAGE)[-1]
    assert durable.data["ttft_ms"] is None
    assert durable.data["streamed"] is False


# ---------------- 流式 + 工具调用 ----------------


async def test_tool_call_assembled_from_stream_fragments_is_executed() -> None:
    """native 工具调用参数分片到达 → 拼接解析 → 真的执行了工具 → 再收尾。"""
    client = StreamingMockClient(
        [_tool_call_fragments(), _finished_chunks("工具跑完了")]
    )
    agent = _build_agent(client)

    final = await agent.run("echo hi")

    assert final == "工具跑完了"
    results = agent.event_stream.get_events_by_type(EventType.TOOL_RESULT)
    assert len(results) == 1
    assert results[0].data["name"] == "echo"
    assert results[0].data["result"] == "hi"

    # 第二轮请求的历史里应带上 tool 消息（工具结果回传模型）
    roles = [m["role"] for m in client.requests[1]["messages"]]
    assert "tool" in roles


async def test_tool_call_argument_deltas_are_streamed_when_enabled() -> None:
    client = StreamingMockClient([_tool_call_fragments(), _finished_chunks("done")])
    agent = _build_agent(client, enable_streaming_tool_call_events=True)

    await agent.run("echo hi")

    events = agent.event_stream.get_events_by_type(EventType.ASSISTANT_STREAMING_TOOL_CALL)
    assert [e.data["arguments"] for e in events] == ['{"text":', '"hi"}']
    assert all(e.data["tool_name"] == "echo" for e in events)


def _click_chunks() -> list[dict[str, Any]]:
    """一个非 finished 动作，让循环进入下一轮。"""
    payload = json.dumps({"action_type": "click", "inputs": {"x": 1}})
    return [_content(payload), _content("", "stop")]


async def test_abort_from_event_subscriber_stops_the_loop() -> None:
    """模拟用户在流式输出中途点「停止」。

    契约（B 迭代后变严）：中止发生在 ``_think`` 期间时，**连本轮的动作都不执行**——
    模型输出可能只是半截，拿它去点按钮/调接口意味着副作用无法撤销。
    所以这里的断言是"没有 action_start、没有第二轮模型调用、没有 final_answer"。
    """
    client = StreamingMockClient([_click_chunks(), _finished_chunks("不应发生")])
    agent = _build_agent(client)

    def stop_on_first_assistant(event: Any) -> None:
        if event.type is EventType.ASSISTANT_MESSAGE:
            agent.controller.abort()

    agent.event_stream.subscribe(stop_on_first_assistant)

    await agent.run("go-click")

    starts = [
        e.data["name"]
        for e in agent.event_stream.get_events_by_type(EventType.ASSISTANT_THINKING_MESSAGE)
        if e.data.get("phase") == "action_start"
    ]
    assert starts == []  # 不再执行半截输出对应的动作
    assert agent.operator.actions == []
    # 中止后：没有再调模型、没有 final_answer、状态停在 ABORTED
    assert len(client.requests) == 1
    assert agent.event_stream.get_events_by_type(EventType.FINAL_ANSWER) == []
    assert agent.controller.status is AgentStatus.ABORTED


async def test_tool_call_ids_survive_streaming() -> None:
    """native 协议的 tool_call_id 必须从分片里带出来，否则 tool 角色消息对不上。"""
    client = StreamingMockClient([_tool_call_fragments(), _finished_chunks("ok")])
    agent = _build_agent(client)

    await agent.run("echo hi")

    calls = agent.event_stream.get_events_by_type(EventType.TOOL_CALL)
    assert calls[0].data["id"] == "call_1"
    result = agent.event_stream.get_events_by_type(EventType.TOOL_RESULT)[0]
    assert result.data["tool_call_id"] == "call_1"

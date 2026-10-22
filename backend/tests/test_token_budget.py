"""上下文预算与裁剪单测（F 迭代）。

最关键的三条约束各有一个专职用例：
1. 不切断 ``assistant(tool_calls)`` 与它的 ``tool`` 结果（否则上游 400）；
2. system 与最近一条 user 永不裁；
3. 优先压工具结果，而不是先丢对话轮次。
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.runtime.memory.token_budget import (
    DEFAULT_CONTEXT_WINDOW,
    TokenBudget,
    estimate_tokens,
    message_groups,
)


def _user(text: str) -> dict[str, Any]:
    return {"role": "user", "content": text}


def _assistant(text: str) -> dict[str, Any]:
    return {"role": "assistant", "content": text}


def _tool_call(name: str = "knowledge_search", args: str = "{}") -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": name, "arguments": args}}
        ],
    }


def _tool_result(content: str, call_id: str = "c1") -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": call_id, "content": content}


def _system(text: str = "你是助手") -> dict[str, Any]:
    return {"role": "system", "content": text}


# ---------------- 估算 ----------------


def test_estimate_grows_with_content() -> None:
    small = estimate_tokens([_user("hi")])
    big = estimate_tokens([_user("x" * 4000)])
    assert big > small


def test_estimate_counts_tool_call_arguments() -> None:
    without_args = estimate_tokens(
        [{"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "f", "arguments": ""}}]}]
    )
    with_args = estimate_tokens(
        [{"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "f", "arguments": "x" * 2000}}]}]
    )
    assert with_args > without_args


# ---------------- 分组 ----------------


def test_message_groups_keeps_tool_call_with_results() -> None:
    """★ 核心：assistant(tool_calls) 与其后的 tool 消息必须在同一组。"""
    messages = [_system(), _user("查一下"), _tool_call(), _tool_result("结果"), _assistant("答")]

    groups = message_groups(messages)

    assert groups == [[0], [1], [2, 3], [4]]


def test_message_groups_handles_multiple_tool_results() -> None:
    messages = [
        _user("q"),
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"id": "a", "function": {"name": "f", "arguments": "{}"}},
                {"id": "b", "function": {"name": "g", "arguments": "{}"}},
            ],
        },
        _tool_result("r1", "a"),
        _tool_result("r2", "b"),
    ]
    assert message_groups(messages) == [[0], [1, 2, 3]]


# ---------------- 预算内不动 ----------------


def test_no_trim_when_under_budget() -> None:
    budget = TokenBudget(context_window=100_000)
    messages = [_system(), _user("你好"), _assistant("你好呀")]

    result = budget.fit(messages)

    assert result.did_trim is False
    assert result.messages == messages
    assert result.dropped_groups == 0


def test_over_limit_detection() -> None:
    budget = TokenBudget(context_window=100, fill_ratio=0.75)
    assert budget.over_limit([_user("x" * 400)]) is True
    assert budget.over_limit([_user("hi")]) is False


def test_limit_tokens_uses_fill_ratio() -> None:
    budget = TokenBudget(context_window=10_000, fill_ratio=0.75)
    assert budget.limit_tokens == 7_500


def test_from_model_uses_declared_window() -> None:
    class Model:
        context_window = 8_000

    assert TokenBudget.from_model(Model()).context_window == 8_000


def test_from_model_falls_back_to_default() -> None:
    class Model:
        context_window = None

    assert TokenBudget.from_model(Model()).context_window == DEFAULT_CONTEXT_WINDOW


# ---------------- 保护 system / 最近 user ----------------


def test_system_and_last_user_survive_trimming() -> None:
    """★ system 与最近一条 user 永不裁。"""
    budget = TokenBudget(context_window=400, fill_ratio=1.0, keep_recent_groups=0)
    messages = [_system("系统指令" * 10), _user("早先的问题" * 50)]
    messages += [_assistant(f"早先回答{i}" * 40) for i in range(6)]
    messages += [_user("最新的问题")]

    result = budget.fit(messages)

    assert result.did_trim is True
    contents = [m.get("content") for m in result.messages]
    assert any("系统指令" in str(c) for c in contents)
    assert contents[-1] == "最新的问题"


def test_trimming_reduces_tokens() -> None:
    budget = TokenBudget(context_window=600, fill_ratio=1.0, keep_recent_groups=1)
    messages = [_system(), _user("q")]
    messages += [_assistant(f"很长的历史 {i} " + "x" * 200) for i in range(8)]
    messages += [_user("最新问题")]

    result = budget.fit(messages)

    assert result.did_trim is True
    assert result.tokens_after < result.tokens_before
    assert result.saved_tokens > 0


def test_empty_observation_does_not_displace_the_real_question() -> None:
    """★ 回归：运行时会把空文本 observation 作为 user 追加在最后。

    若按"最后一条 user"做保护，保护到的是空占位，**真正的问题可能被裁掉**。
    锚点必须是"最后一条非空 user"，并保护它之后的整段尾部。
    """
    budget = TokenBudget(context_window=300, fill_ratio=1.0, keep_recent_groups=0)
    messages = [_system(), _user("真正的提问")] + [
        _assistant("x" * 300) for _ in range(5)
    ]
    messages += [{"role": "user", "content": ""}]  # 环境观察占位

    result = budget.fit(messages)

    contents = [m.get("content") for m in result.messages]
    assert "真正的提问" in contents, "真正的问题被裁掉了"
    assert contents[-1] == ""  # 尾部（含占位）一并保留


# ---------------- 工具调用不被切断 ----------------


def test_never_splits_tool_call_from_its_results() -> None:
    """★ 裁剪后不允许出现"有 tool 结果但没有对应 tool_calls"的孤立消息。"""
    budget = TokenBudget(context_window=500, fill_ratio=1.0, keep_recent_groups=0)
    messages = [_system(), _user("查资料")]
    for index in range(6):
        messages.append(_tool_call("knowledge_search", "x" * 100))
        messages.append(_tool_result("检索结果 " + "y" * 200, "c1"))
        messages.append(_assistant(f"第 {index} 轮总结"))
    messages.append(_user("最终问题"))

    result = budget.fit(messages)

    # 逐条检查：每个 tool 消息前面必须能找到其所属的 assistant(tool_calls)
    open_call_ids: set[str] = set()
    for message in result.messages:
        if message.get("role") == "assistant" and message.get("tool_calls"):
            open_call_ids = {c.get("id") for c in message["tool_calls"]}
        elif message.get("role") == "tool":
            assert message.get("tool_call_id") in open_call_ids, "出现了孤立的 tool 结果"
        else:
            open_call_ids = set()


def test_groups_are_dropped_whole() -> None:
    """丢组必须整组丢：不能留下半个工具调用组。"""
    budget = TokenBudget(context_window=400, fill_ratio=1.0, keep_recent_groups=0)
    messages = [_system(), _user("q")]
    for _ in range(5):
        messages.append(_tool_call())
        messages.append(_tool_result("r" * 300))
    messages.append(_user("最新"))

    result = budget.fit(messages)

    assistants = [
        m for m in result.messages
        if m.get("role") == "assistant" and m.get("tool_calls")
    ]
    tools = [m for m in result.messages if m.get("role") == "tool"]
    assert len(assistants) == len(tools)  # 成对保留


# ---------------- 优先压工具结果 ----------------


def test_tool_results_compressed_before_dropping_turns() -> None:
    """★ 工具结果最长且可丢弃 → 先压它，而不是先丢对话轮次。"""
    budget = TokenBudget(
        context_window=1_000, fill_ratio=1.0, keep_recent_groups=3, tool_result_keep_chars=100
    )
    messages = [
        _system(),
        _user("读一下这个文件"),
        _tool_call("read_workspace_file"),
        _tool_result("F" * 3000),
        _assistant("读完了"),
        _user("最新问题"),
    ]

    result = budget.fit(messages)

    assert result.compressed_tool_results == 1
    assert result.dropped_groups == 0  # 只压了结果，没丢轮次
    tool_message = next(m for m in result.messages if m.get("role") == "tool")
    assert "已压缩" in tool_message["content"]
    assert len(tool_message["content"]) < 3000


def test_short_tool_results_untouched() -> None:
    budget = TokenBudget(context_window=10_000, fill_ratio=1.0, tool_result_keep_chars=400)
    messages = [_system(), _user("q"), _tool_call(), _tool_result("短结果"), _user("最新")]

    result = budget.fit(messages)

    assert result.compressed_tool_results == 0
    assert result.did_trim is False


# ---------------- 紧急收紧（上下文超长后） ----------------


def test_tighter_ratio_trims_more() -> None:
    messages = [_system(), _user("q")] + [_assistant("x" * 500) for _ in range(6)]
    messages.append(_user("最新"))

    loose = TokenBudget(context_window=5_000, fill_ratio=0.9, keep_recent_groups=0)
    tight = TokenBudget(context_window=5_000, fill_ratio=0.2, keep_recent_groups=0)

    assert tight.fit(messages).tokens_after <= loose.fit(messages).tokens_after


# ---------------- 与 Agent 集成 ----------------


class RecordingClient:
    """记录收到的 messages，返回固定回答。

    ``fail_before_output=True`` 模拟**请求被上游直接拒绝**（上下文超长的真实形态：
    400 在读第一个 token 之前就返回了）。若让它先吐一个 chunk 再失败，就会变成
    "已输出→不可重试"，那是另一个场景。
    """

    supports_streaming = True

    def __init__(
        self,
        answer: str = "完成",
        fail_with: Exception | None = None,
        *,
        fail_before_output: bool = True,
    ) -> None:
        self.answer = answer
        self.fail_with = fail_with
        self.fail_before_output = fail_before_output
        self.requests: list[dict[str, Any]] = []
        self.calls = 0

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        self.requests.append(request)
        self.calls += 1
        if self.fail_with is not None and self.calls == 1:
            if self.fail_before_output:
                raise self.fail_with
            yield {"choices": [{"index": 0, "delta": {"content": "x"}}]}
            raise self.fail_with
        yield {"choices": [{"index": 0, "delta": {"content": self.answer}}]}


def _agent(client: Any, **kwargs: Any) -> Any:
    from app.runtime.core.agent import Agent
    from app.runtime.event.bus import EventStreamProcessor
    from app.runtime.model.base import AgentModel
    from app.runtime.operator.base import ActionResult, Observation, Operator
    from app.runtime.tool.registry import ToolManager

    class NoopOperator(Operator):
        name = "noop"

        async def observe(self) -> Observation:
            return Observation(type="text", content="")

        async def execute(self, action: Any) -> ActionResult:
            return ActionResult(success=True)

    return Agent(
        instructions="t",
        model=AgentModel(id="deepseek-chat", provider="deepseek"),
        client=client,
        tool_manager=ToolManager(),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
        **kwargs,
    )


async def test_agent_emits_context_trimmed_event() -> None:
    """裁剪必须发 SYSTEM 事件：否则"模型为什么忘了前面的话"无从解释。"""
    finished = json.dumps({"action_type": "finished", "answer": "好"})
    client = RecordingClient(finished)
    agent = _agent(client, token_budget=TokenBudget(context_window=200, fill_ratio=1.0))

    # 先灌入大量历史（直接往事件流塞 assistant 消息）
    from app.runtime.event.events import EventType

    for index in range(8):
        agent.event_stream.create_event(
            EventType.ASSISTANT_MESSAGE, {"content": f"历史 {index} " + "x" * 300}
        )

    await agent.run("现在回答")

    trims = [
        event.data
        for event in agent.event_stream.get_events_by_type(EventType.SYSTEM)
        if event.data.get("event") == "context_trimmed"
    ]
    assert trims, "应发出 context_trimmed 事件"
    assert trims[0]["tokens_before"] > trims[0]["tokens_after"]


async def test_agent_sends_trimmed_messages_to_model() -> None:
    finished = json.dumps({"action_type": "finished", "answer": "好"})
    client = RecordingClient(finished)
    agent = _agent(client, token_budget=TokenBudget(context_window=200, fill_ratio=1.0))

    from app.runtime.event.events import EventType

    for index in range(8):
        agent.event_stream.create_event(
            EventType.ASSISTANT_MESSAGE, {"content": f"历史 {index} " + "x" * 300}
        )
    await agent.run("现在回答")

    sent = client.requests[-1]["messages"]
    # system 必须还在
    assert sent[0]["role"] == "system"
    # 真正的问题必须在（注意：运行时会在它后面再追加一条空的 observation 占位，
    # 所以不能断言"最后一条就是问题"）
    non_empty_users = [
        m["content"] for m in sent if m.get("role") == "user" and str(m.get("content")).strip()
    ]
    assert non_empty_users[-1] == "现在回答"
    # 中间的历史被裁掉了
    assert len(sent) < 10


async def test_agent_retries_once_with_tighter_budget_on_overflow() -> None:
    """上下文超长 → 收紧预算再试一次（只一次）。"""
    from app.runtime.core.runner.stream_adapter import StreamInterrupted

    class Overflow(Exception):
        status_code = 400

        def __init__(self) -> None:
            super().__init__("This model's maximum context length is 65536 tokens")

    # 第一次就失败（且未先输出），之后成功
    client = RecordingClient(
        json.dumps({"action_type": "finished", "answer": "好"}), fail_with=Overflow()
    )
    agent = _agent(client, token_budget=TokenBudget(context_window=2000, fill_ratio=0.9))

    from app.runtime.event.events import EventType

    for index in range(4):
        agent.event_stream.create_event(
            EventType.ASSISTANT_MESSAGE, {"content": f"历史 {index} " + "x" * 400}
        )

    answer = await agent.run("现在回答")

    assert answer == "好"
    assert client.calls == 2  # 一次失败 + 一次收紧后成功
    events = [
        event.data
        for event in agent.event_stream.get_events_by_type(EventType.SYSTEM)
        if event.data.get("event") == "context_overflow_retry"
    ]
    assert events, "应发出 context_overflow_retry 事件"
    _ = StreamInterrupted  # 保持导入可用于调试


async def test_overflow_retry_happens_only_once() -> None:
    """连续超长不应无限收紧重试。"""

    class Overflow(Exception):
        status_code = 400

        def __init__(self) -> None:
            super().__init__("maximum context length exceeded")

    class AlwaysOverflow:
        supports_streaming = True
        calls = 0

        async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
            type(self).calls += 1
            raise Overflow()
            yield {}  # pragma: no cover

    agent = _agent(AlwaysOverflow(), token_budget=TokenBudget(context_window=2000))

    # 拒绝本身被适配器包成 StreamInterrupted（携带 emitted/chunk_count），
    # 断言具体类型而不是 Exception —— 后者会把"正确的失败"和"意外的崩溃"混在一起
    from app.runtime.core.runner.stream_adapter import StreamInterrupted

    with pytest.raises(StreamInterrupted):
        await agent.run("问题")

    assert AlwaysOverflow.calls <= 2  # 首次 + 至多一次收紧重试

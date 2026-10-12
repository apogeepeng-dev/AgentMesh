"""StreamAdapter 单测：chunk → 事件 + 指标（对应 tarko `runner/llm-processor.ts` 的事件段）。

用假时钟让 TTFT/TTLT 逐位可断言——否则延迟类断言只能写成"大于 0"，等于没测。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from app.runtime.core.runner.stream_adapter import StreamAdapter
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.tool.engine.native import NativeToolCallEngine


class FakeClock:
    """按脚本返回时间戳；脚本用完后固定返回最后一个值。"""

    def __init__(self, values: list[float]) -> None:
        self._values = list(values)
        self._last = values[-1] if values else 0.0

    def __call__(self) -> float:
        if self._values:
            self._last = self._values.pop(0)
        return self._last


async def _aiter(chunks: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    for chunk in chunks:
        yield chunk


def _content_chunk(text: str, finish_reason: str | None = None) -> dict[str, Any]:
    return {
        "choices": [
            {"index": 0, "delta": {"content": text}, "finish_reason": finish_reason}
        ]
    }


def _reasoning_chunk(text: str) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": {"reasoning_content": text}}]}


def _adapter(
    stream: EventStreamProcessor, *, real_stream: bool = True, clock: Any = None, **kwargs: Any
) -> StreamAdapter:
    return StreamAdapter(
        stream,
        real_stream=real_stream,
        clock=clock or FakeClock([0.0]),
        **kwargs,
    )


# ---------------- 正文增量 ----------------


async def test_content_deltas_become_incremental_streaming_events() -> None:
    stream = EventStreamProcessor()
    adapter = _adapter(stream)
    engine = NativeToolCallEngine()

    result = await adapter.consume(
        _aiter([_content_chunk("你"), _content_chunk("好"), _content_chunk("", "stop")]),
        engine,
        "msg-1",
    )

    events = stream.get_events_by_type(EventType.ASSISTANT_STREAMING_MESSAGE)
    # 只带增量（不是累计），由客户端累加——与 tarko MessageHandler 一致
    assert [e.data["content"] for e in events] == ["你", "好"]
    assert all(e.data["message_id"] == "msg-1" for e in events)
    # is_complete 取自当前 chunk 的 finish_reason：前两片还没结束
    assert [e.data["is_complete"] for e in events] == [False, False]
    # 收敛后的完整正文
    assert result.parsed.content == "你好"
    assert result.parsed.finish_reason == "stop"
    assert result.chunk_count == 3


async def test_finish_reason_marks_the_chunk_complete() -> None:
    stream = EventStreamProcessor()
    adapter = _adapter(stream)

    await adapter.consume(
        _aiter([_content_chunk("done", "stop")]), NativeToolCallEngine(), "m"
    )

    event = stream.get_events_by_type(EventType.ASSISTANT_STREAMING_MESSAGE)[0]
    assert event.data["is_complete"] is True


# ---------------- 思考（reasoning）增量 ----------------


async def test_reasoning_streams_then_finalizes_with_duration() -> None:
    stream = EventStreamProcessor()
    # start=0.0, chunk1=0.1, chunk2=0.2, chunk3(收尾/落定)=0.5, end=0.6
    adapter = _adapter(stream, clock=FakeClock([0.0, 0.1, 0.2, 0.5, 0.6]))

    result = await adapter.consume(
        _aiter(
            [
                _reasoning_chunk("因为"),
                _reasoning_chunk("所以"),
                _content_chunk("答案", "stop"),
            ]
        ),
        NativeToolCallEngine(),
        "msg-2",
    )

    streaming = stream.get_events_by_type(EventType.ASSISTANT_STREAMING_THINKING_MESSAGE)
    assert [e.data["content"] for e in streaming] == ["因为", "所以"]
    assert all(e.data["message_id"] == "msg-2" for e in streaming)

    # 思考结束补一条**非流式**事件落定完整思考文本 + 耗时（对齐 tarko）
    finalized = stream.get_events_by_type(EventType.ASSISTANT_THINKING_MESSAGE)
    assert len(finalized) == 1
    assert finalized[0].data["phase"] == "reasoning"
    assert finalized[0].data["content"] == "因为所以"
    assert finalized[0].data["is_complete"] is True
    # 耗时 = 落定时刻(0.5) - 首次收到思考(0.1) = 400ms
    assert finalized[0].data["thinking_duration_ms"] == 400.0

    assert result.parsed.reasoning_content == "因为所以"


async def test_reasoning_that_runs_to_the_end_still_finalizes() -> None:
    """思考内容一路流到结束（后面没有"无思考"的 chunk 触发落定）时也要补发。"""
    stream = EventStreamProcessor()
    adapter = _adapter(stream, clock=FakeClock([0.0, 0.1, 0.3]))

    await adapter.consume(_aiter([_reasoning_chunk("一直想")]), NativeToolCallEngine(), "m")

    finalized = stream.get_events_by_type(EventType.ASSISTANT_THINKING_MESSAGE)
    assert len(finalized) == 1
    assert finalized[0].data["content"] == "一直想"
    assert finalized[0].data["thinking_duration_ms"] == 200.0


# ---------------- 指标口径 ----------------


async def test_ttft_is_first_chunk_and_ttlt_is_total() -> None:
    stream = EventStreamProcessor()
    adapter = _adapter(stream, clock=FakeClock([100.0, 100.5, 101.0, 101.5]))

    result = await adapter.consume(
        _aiter([_content_chunk("a"), _content_chunk("b", "stop")]),
        NativeToolCallEngine(),
        "m",
    )

    assert result.ttft_ms == 500.0  # 首个 chunk 到达时刻 - 请求开始
    assert result.ttlt_ms == 1500.0  # 流结束 - 请求开始
    assert result.streamed is True


async def test_first_content_ms_skips_empty_opening_chunk() -> None:
    """首字延迟的口径差：DeepSeek 会先发 content 为空、只带 role 的 chunk。

    实测该 chunk 约 145ms 到达、真正的第一个 token 约 784ms——只报 ttft_ms
    会把"用户看到第一个字的时间"虚低约 4.4 倍。所以两个口径都留。
    """
    stream = EventStreamProcessor()
    adapter = _adapter(stream, clock=FakeClock([100.0, 100.145, 100.784, 100.9, 101.2]))

    result = await adapter.consume(
        _aiter(
            [
                # 开流 chunk：content 是空串，只有 role
                {"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]},
                _content_chunk("你"),
                _content_chunk("好", "stop"),
            ]
        ),
        NativeToolCallEngine(),
        "m",
    )

    assert result.ttft_ms == 145.0  # 流已打开
    assert result.first_content_ms == 784.0  # 用户真正看到第一个字
    assert result.ttlt_ms == 1200.0


async def test_first_content_ms_is_none_when_nothing_has_content() -> None:
    stream = EventStreamProcessor()
    adapter = _adapter(stream, clock=FakeClock([0.0, 0.1]))

    result = await adapter.consume(
        _aiter([{"choices": [{"index": 0, "delta": {"role": "assistant"}}]}]),
        NativeToolCallEngine(),
        "m",
    )

    assert result.ttft_ms == 100.0
    assert result.first_content_ms is None


async def test_non_streaming_backend_is_flagged() -> None:
    """非真流式时 TTFT 实际是整段响应耗时，必须标 streamed=False 免得当指标报出去。"""
    stream = EventStreamProcessor()
    adapter = _adapter(stream, real_stream=False, clock=FakeClock([0.0, 2.0]))

    result = await adapter.consume(
        _aiter([_content_chunk("全部内容", "stop")]), NativeToolCallEngine(), "m"
    )

    assert result.streamed is False
    assert result.ttlt_ms == 2000.0


async def test_empty_stream_reports_no_metrics() -> None:
    """一个 chunk 都没收到时不给指标，避免把 0 当"极快"报出去。"""
    stream = EventStreamProcessor()
    adapter = _adapter(stream)

    result = await adapter.consume(_aiter([]), NativeToolCallEngine(), "m")

    assert result.ttft_ms is None
    assert result.ttlt_ms is None
    assert result.chunk_count == 0
    assert result.emitted_stream_events is False
    assert stream.get_events() == []


async def test_usage_is_taken_from_the_chunk_that_carries_it() -> None:
    stream = EventStreamProcessor()
    adapter = _adapter(stream)

    result = await adapter.consume(
        _aiter(
            [
                _content_chunk("x"),
                {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 4}},
            ]
        ),
        NativeToolCallEngine(),
        "m",
    )

    assert result.usage == {"prompt_tokens": 9, "completion_tokens": 4}


# ---------------- 流式工具调用参数 ----------------


def _tool_call_chunks() -> list[dict[str, Any]]:
    """native 协议下、参数分两片到达的一个 tool call。"""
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
                                "function": {"name": "echo", "arguments": '{"te'},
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
                        "tool_calls": [
                            {"index": 0, "function": {"arguments": 'xt": "hi"}'}}
                        ]
                    },
                }
            ]
        },
        _content_chunk("", "tool_calls"),
    ]


async def test_streaming_tool_call_events_off_by_default() -> None:
    """与 tarko `enableStreamingToolCallEvents` 同默认值（false）。"""
    stream = EventStreamProcessor()
    adapter = _adapter(stream)

    result = await adapter.consume(_aiter(_tool_call_chunks()), NativeToolCallEngine(), "m")

    assert stream.get_events_by_type(EventType.ASSISTANT_STREAMING_TOOL_CALL) == []
    # 但收敛后的工具调用是完整的（参数由引擎拼接后解析）
    assert len(result.parsed.tool_calls) == 1
    assert result.parsed.tool_calls[0].name == "echo"
    assert result.parsed.tool_calls[0].arguments == {"text": "hi"}


async def test_streaming_tool_call_events_carry_argument_deltas() -> None:
    stream = EventStreamProcessor()
    adapter = _adapter(stream, enable_streaming_tool_call_events=True)

    await adapter.consume(_aiter(_tool_call_chunks()), NativeToolCallEngine(), "msg-3")

    events = stream.get_events_by_type(EventType.ASSISTANT_STREAMING_TOOL_CALL)
    # 参数是**分片**（客户端累加），不是最终对象——这是流式可视化的前提
    assert [e.data["arguments"] for e in events] == ['{"te', 'xt": "hi"}']
    assert all(e.data["tool_call_id"] == "call_1" for e in events)
    assert all(e.data["tool_name"] == "echo" for e in events)
    assert all(e.data["message_id"] == "msg-3" for e in events)
    # 拼起来就是完整参数
    assert "".join(e.data["arguments"] for e in events) == '{"text": "hi"}'

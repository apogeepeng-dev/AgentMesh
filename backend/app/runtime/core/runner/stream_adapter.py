"""流式适配器（StreamAdapter，对应 tarko `agent/src/agent/runner/llm-processor.ts` 的事件段）。

职责：把模型返回的 chunk 序列**同时**喂给两个消费者——

1. ``ToolCallEngine.process_stream_chunk``：增量解析（累计正文、按 index 归拢
   native 工具调用分片、记录 finish_reason），结束时 ``finalize_stream`` 收敛成
   :class:`ParsedModelResponse`；
2. 事件流：把增量广播成 ``assistant_streaming_*`` 事件，前端据此做打字机渲染。

**为什么流式解析逻辑不放在 Agent 里**：`Agent` 只管循环（观察→思考→行动），
"怎么把一堆 chunk 变成一个响应 + 一串事件"是可单独测试、可替换的职责。
这正是 §5.2 要求的 runner 四子组件里 `StreamAdapter` 的位置。

四条对齐 tarko 真实实现的设计约定（每条都有对应的单测）：

1. **增量而非累计**：``content`` 只带本 chunk 的增量，由客户端累加
   （tarko `MessageHandler` 就是 ``existing + event.content``）。
2. **``is_complete`` 取自当前 chunk 的 ``finish_reason``**，语义是"这条消息是否
   已结束"，而不是"这是最后一个 chunk"。因此正文增量通常 ``is_complete=False``，
   客户端靠随后到来的 durable ``assistant_message`` 落定整条消息（两者用
   ``message_id`` 关联）。
3. **思考结束时补一条非流式 ``assistant_thinking_message``**（带完整思考文本与
   耗时）——流式只做实时预览，落定用非流式事件，与 tarko 一致。该事件带
   ``phase="reasoning"`` 以区别于本项目用同一事件类型承载的"动作执行状态"。
4. **TTFT 记在收到第一个 chunk 时**（不要求该 chunk 有内容），TTLT 记在流结束时；
   口径与 tarko 一致。**若后端不是真流式**（``real_stream=False``，如测试替身或
   退化实现），TTFT 实际等于整段响应耗时，此时 ``streamed=False`` 明确标注，
   避免把假的首字延迟当指标报出去。
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.tool.engine.base import ParsedModelResponse, ToolCallEngine

"""
调用 runtime/tool/engine 解析--> 收敛成 ParsedModelResponse，事件流广播给前端打字机渲染。

它把 AsyncIterator[chunk] 适配成 Agent 需要的两样东西：
一个收敛后的 ParsedModelResponse（给 run() 判断下一步）
一串事件（给事件流广播）
chunk 的形状是供应商定的，Agent 不该知道 —— Adapter 负责翻译

"""

def _ms(seconds: float) -> float:
    """秒 → 毫秒，并**在源头取整**。

    浮点减法会给出 ``199.99999999999997`` 这种值，而延迟数字会进事件流、进
    Trace、进评测报告——不该带着 15 位小数到处走。3 位小数对毫秒足够。
    """
    return round(seconds * 1000, 3)


@dataclass
class StreamResult:
    """一次模型调用（流式或非流式）的收敛结果与性能指标。"""

    parsed: ParsedModelResponse
    usage: dict[str, Any] | None = None
    #: 首字延迟（毫秒）。**口径对齐 tarko：首个 chunk 到达即算**，等于"流已打开"。
    #: 注意它不等于"用户看到第一个字"——见 ``first_content_ms``。
    ttft_ms: float | None = None
    #: 首个**带内容**的 chunk 到达时间（毫秒）：用户真正看到第一个字的时间。
    #: 实测 DeepSeek 会先发一个 content 为空、只带 role 的 chunk（约 145ms），
    #: 真正的第一个 token 在约 784ms——若只报 ttft_ms 就虚低约 4.4 倍。
    first_content_ms: float | None = None
    #: 末字延迟（毫秒），即本次模型调用总耗时。
    ttlt_ms: float | None = None
    chunk_count: int = 0
    #: 是否真实流式（决定 ttft_ms 的口径是否可信）
    streamed: bool = False
    #: 流式事件是否真的发出去过（``stream=False`` 或整段空响应时为 False）
    emitted_stream_events: bool = False
    #: 是否因中止信号而提前结束（此时 ``parsed`` 是**已到达部分**的收敛结果）
    aborted: bool = False
    metrics: dict[str, Any] = field(default_factory=dict)


class StreamInterrupted(RuntimeError):
    """流式调用中途失败，且携带"已经吐出去多少"的信息。

    **为什么需要这个异常**（G 迭代）：重试是分层判断的——
    如果失败发生在**已经向前端吐出正文之后**，重试会造成内容重复
    （用户看到同一段话两遍），所以必须在异常里带上"是否已输出"。
    直接抛原始异常的话，上层只能猜。
    """

    def __init__(self, original: BaseException, *, emitted: bool, chunk_count: int) -> None:
        super().__init__(str(original) or original.__class__.__name__)
        self.original = original
        self.emitted = emitted
        self.chunk_count = chunk_count


class StreamAdapter:
    """把 chunk 流收敛成「一个响应 + 一串事件」。"""

    def __init__(
        self,
        event_stream: EventStreamProcessor,
        *,
        real_stream: bool = False,
        enable_streaming_tool_call_events: bool = False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.event_stream = event_stream
        self.real_stream = real_stream
        # 与 tarko `enableStreamingToolCallEvents` 同默认值（false）：
        # 逐片广播工具调用参数有额外开销，默认关闭，调试/需要实时可视时再开。
        self.enable_streaming_tool_call_events = enable_streaming_tool_call_events
        self._clock = clock

    async def consume(
        self,
        chunks: AsyncIterator[dict[str, Any]],
        engine: ToolCallEngine,
        message_id: str,
        should_abort: Callable[[], bool] | None = None,
    ) -> StreamResult:
        """消费 chunk 流，广播流式事件，返回收敛后的响应与指标。

        ``should_abort`` 提供 **chunk 级**的中止检查：用户点"停止"后不必等整段
        回答生成完，下一个 chunk 到达时就会跳出循环；已生成的部分仍会收敛，
        便于调用方记录"被截断在哪里"。
        """
        state = engine.init_stream_state()
        started_at = self._clock()
        first_chunk_at: float | None = None
        first_content_at: float | None = None
        usage: dict[str, Any] | None = None
        chunk_count = 0
        emitted = False
        aborted = False
        thinking_started_at: float | None = None
        thinking_finalized = False

        try:
            async for chunk in chunks:
                if should_abort is not None and should_abort():
                    aborted = True
                    break
                chunk_count += 1
                now = self._clock()
                if first_chunk_at is None:
                    first_chunk_at = now
                if chunk.get("usage"):
                    usage = chunk["usage"]  # 流式下 usage 只在最后一个 chunk

                delta = engine.process_stream_chunk(chunk, state)
                complete = bool(state.finish_reason)

                if delta.reasoning_delta:
                    if thinking_started_at is None:
                        thinking_started_at = now
                    self.event_stream.create_event(
                        EventType.ASSISTANT_STREAMING_THINKING_MESSAGE,
                        {
                            "content": delta.reasoning_delta,
                            "is_complete": complete,
                            "message_id": message_id,
                        },
                    )
                    emitted = True
                elif thinking_started_at is not None and not thinking_finalized:
                    # 思考内容已结束：用非流式事件落定完整思考文本 + 耗时（对齐 tarko）
                    thinking_finalized = True
                    self.event_stream.create_event(
                        EventType.ASSISTANT_THINKING_MESSAGE,
                        {
                            "phase": "reasoning",
                            "content": state.reasoning_content,
                            "is_complete": True,
                            "message_id": message_id,
                            "thinking_duration_ms": _ms(now - thinking_started_at),
                        },
                    )

                if delta.content_delta:
                    if first_content_at is None:
                        first_content_at = now
                    self.event_stream.create_event(
                        EventType.ASSISTANT_STREAMING_MESSAGE,
                        {
                            "content": delta.content_delta,
                            "is_complete": complete,
                            "message_id": message_id,
                        },
                    )
                    emitted = True

                if self.enable_streaming_tool_call_events:
                    for arg_delta in delta.argument_deltas:
                        self.event_stream.create_event(
                            EventType.ASSISTANT_STREAMING_TOOL_CALL,
                            {
                                "tool_call_id": arg_delta.tool_call_id,
                                "tool_name": self._tool_name_at(state, arg_delta.index),
                                "arguments": arg_delta.arguments_delta,
                                "is_complete": complete,
                                "message_id": message_id,
                            },
                        )
                        emitted = True
        except Exception as exc:
            # 携带"是否已输出"向上抛，交给 ErrorHandler 决定能不能重试
            raise StreamInterrupted(exc, emitted=emitted, chunk_count=chunk_count) from exc

        # 思考内容一路流到结束（末尾没有"无思考"的 chunk 触发落定）时补发
        if thinking_started_at is not None and not thinking_finalized:
            self.event_stream.create_event(
                EventType.ASSISTANT_THINKING_MESSAGE,
                {
                    "phase": "reasoning",
                    "content": state.reasoning_content,
                    "is_complete": True,
                    "message_id": message_id,
                    "thinking_duration_ms": _ms(self._clock() - thinking_started_at),
                },
            )

        ended_at = self._clock()
        parsed = engine.finalize_stream(state)
        return StreamResult(
            parsed=parsed,
            usage=usage,
            # 一个 chunk 都没收到时不给指标，避免把 0 当"极快"报出去
            ttft_ms=_ms(first_chunk_at - started_at) if first_chunk_at else None,
            first_content_ms=(
                _ms(first_content_at - started_at) if first_content_at else None
            ),
            ttlt_ms=_ms(ended_at - started_at) if chunk_count else None,
            chunk_count=chunk_count,
            streamed=self.real_stream,
            emitted_stream_events=emitted,
            aborted=aborted,
        )

    @staticmethod
    def _tool_name_at(state: Any, index: int) -> str:
        """取第 index 个 tool call 当前已知的名字（可能还没到达，返回空串）。"""
        tool_calls = getattr(state, "tool_calls", None) or []
        if 0 <= index < len(tool_calls):
            return str(getattr(tool_calls[index], "name", "") or "")
        return ""

"""ToolProcessor 单测：执行 + 事件追踪 + hook + 超时。"""

from __future__ import annotations

import asyncio
from typing import Any

from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.tool.base import Tool, ToolCall
from app.runtime.tool.processor import ToolProcessor
from app.runtime.tool.registry import ToolManager


async def _echo(text: str) -> str:
    return text


def _manager(tool: Tool) -> ToolManager:
    return ToolManager([tool])


async def test_process_tool_calls_executes_and_emits_events() -> None:
    stream = EventStreamProcessor()
    processor = ToolProcessor(
        _manager(Tool(name="echo", description="", parameters={"type": "object"}, function=_echo)),
        stream,
    )

    results = await processor.process_tool_calls(
        [ToolCall(name="echo", arguments={"text": "hi"})]
    )

    assert results[0].result == "hi"
    assert results[0].error is None
    assert len(stream.get_events_by_type(EventType.TOOL_CALL)) == 1
    results_events = stream.get_events_by_type(EventType.TOOL_RESULT)
    assert len(results_events) == 1
    assert results_events[0].data["ok"] is True
    assert results_events[0].data["execution_time_ms"] is not None


async def test_hooks_called() -> None:
    calls: list[tuple[str, Any]] = []

    async def on_before(tc: ToolCall) -> None:
        calls.append(("before", tc.name))

    async def on_after(tc: ToolCall, tr: Any) -> None:
        calls.append(("after", tr.result))

    processor = ToolProcessor(
        _manager(Tool(name="echo", description="", parameters={"type": "object"}, function=_echo)),
        EventStreamProcessor(),
        on_before=on_before,
        on_after=on_after,
    )
    await processor.process_tool_calls([ToolCall(name="echo", arguments={"text": "x"})])

    assert calls == [("before", "echo"), ("after", "x")]


async def test_error_hook_called() -> None:
    async def failing(**kwargs: Any) -> Any:
        raise ValueError("boom")

    errors: list[str] = []

    async def on_error(tc: ToolCall, tr: Any) -> None:
        errors.append(tr.error)

    processor = ToolProcessor(
        _manager(Tool(name="failing", description="", parameters={}, function=failing)),
        EventStreamProcessor(),
        on_error=on_error,
    )
    results = await processor.process_tool_calls([ToolCall(name="failing", arguments={})])

    assert results[0].error == "boom"
    assert errors == ["boom"]


async def test_timeout_produces_error() -> None:
    async def slow(**kwargs: Any) -> Any:
        await asyncio.sleep(1)
        return "done"

    processor = ToolProcessor(
        _manager(Tool(name="slow", description="", parameters={}, function=slow)),
        EventStreamProcessor(),
        timeout_seconds=0.01,
    )
    results = await processor.process_tool_calls([ToolCall(name="slow", arguments={})])

    assert results[0].error is not None
    assert "timed out" in results[0].error

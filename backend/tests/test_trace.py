"""Trace 构建单测：从事件派生 latency/llm/tool/tokens/cost。"""

from __future__ import annotations

import pytest

from app.dao.entities import StoredEvent
from app.observability.trace import build_trace


def _event(seq: int, type_: str, ts: float, data: dict | None = None) -> StoredEvent:
    return StoredEvent(
        id=f"e{seq}", task_id="t1", type=type_, seq=seq, timestamp=ts, data=data or {}
    )


def test_build_trace_from_events() -> None:
    events = [
        _event(1, "agent_run_start", 100.0),
        _event(
            2,
            "assistant_message",
            101.0,
            {"usage": {"prompt_tokens": 100, "completion_tokens": 50}},
        ),
        _event(3, "tool_call", 102.0, {"name": "echo"}),
        _event(4, "tool_result", 103.0, {"error": None}),
        _event(5, "final_answer", 104.0),
    ]

    trace = build_trace("t1", events, model_id="deepseek-chat")

    assert trace.event_count == 5
    assert trace.latency_ms == pytest.approx(4000.0)
    assert trace.total_prompt_tokens == 100
    assert trace.total_completion_tokens == 50
    assert len(trace.llm_calls) == 1
    assert trace.llm_calls[0].model == "deepseek-chat"
    assert len(trace.tool_calls) == 1
    assert trace.tool_calls[0].name == "echo"


def test_build_trace_links_tool_error() -> None:
    events = [
        _event(1, "tool_call", 100.0, {"name": "delete"}),
        _event(2, "tool_result", 101.0, {"error": "permission denied"}),
    ]

    trace = build_trace("t1", events)

    assert trace.tool_calls[0].error == "permission denied"


def test_build_trace_empty_events() -> None:
    trace = build_trace("t1", [])
    assert trace.event_count == 0
    assert trace.latency_ms is None

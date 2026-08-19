"""Trace 模型与构建（对应 PROJECT_PLAN §14.1 事件驱动 Trace）。"""

from __future__ import annotations

from pydantic import BaseModel

from app.dao.entities import StoredEvent
from app.observability.cost import CostCalculator


class LlmCall(BaseModel):
    """一次模型调用及其 token/cost。"""

    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0


class ToolCallTrace(BaseModel):
    """一次工具调用（成功/失败）。"""

    name: str
    error: str | None = None


class Trace(BaseModel):
    """一次任务的完整 Trace（从事件流派生）。"""

    task_id: str
    started_at: float | None = None
    ended_at: float | None = None
    latency_ms: float | None = None
    event_count: int = 0
    llm_calls: list[LlmCall] = []
    tool_calls: list[ToolCallTrace] = []
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_cost: float = 0.0
    success: bool = False


def build_trace(
    task_id: str,
    events: list[StoredEvent],
    model_id: str = "",
    cost_calculator: CostCalculator | None = None,
) -> Trace:
    """把某任务的持久化事件聚合成结构化 Trace。"""
    calc = cost_calculator or CostCalculator()

    llm_calls: list[LlmCall] = []
    tool_calls: list[ToolCallTrace] = []
    total_prompt = 0
    total_completion = 0

    for event in events:
        if event.type == "assistant_message":
            usage = event.data.get("usage") or {}
            prompt = int(usage.get("prompt_tokens", 0))
            completion = int(usage.get("completion_tokens", 0))
            total_prompt += prompt
            total_completion += completion
            llm_calls.append(
                LlmCall(
                    model=model_id,
                    prompt_tokens=prompt,
                    completion_tokens=completion,
                    cost=calc.cost(model_id, prompt, completion),
                )
            )
        elif event.type == "tool_call":
            tool_calls.append(ToolCallTrace(name=event.data.get("name", "")))
        elif event.type == "tool_result" and event.data.get("error") and tool_calls:
            tool_calls[-1].error = event.data["error"]

    started = events[0].timestamp if events else None
    ended = events[-1].timestamp if events else None
    latency = (ended - started) * 1000 if started is not None and ended is not None else None

    return Trace(
        task_id=task_id,
        started_at=started,
        ended_at=ended,
        latency_ms=latency,
        event_count=len(events),
        llm_calls=llm_calls,
        tool_calls=tool_calls,
        total_prompt_tokens=total_prompt,
        total_completion_tokens=total_completion,
        total_cost=sum(c.cost for c in llm_calls),
        success=any(e.type == "final_answer" for e in events),
    )

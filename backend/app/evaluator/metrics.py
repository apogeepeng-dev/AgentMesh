"""指标计算（对应 PROJECT_PLAN §26）。"""

from __future__ import annotations

from dataclasses import dataclass

from app.observability.trace import Trace


@dataclass
class EvalMetrics:
    total: int
    success: int
    success_rate: float
    avg_latency_ms: float
    avg_tokens: float
    avg_cost: float
    avg_tool_calls: float
    tool_error_count: int


def compute_metrics(traces: list[Trace]) -> EvalMetrics:
    """从一组 Trace 聚合评估指标。"""
    total = len(traces)
    if total == 0:
        return EvalMetrics(0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)

    success = sum(1 for t in traces if t.success)
    latencies = [t.latency_ms for t in traces if t.latency_ms is not None]
    tokens = [t.total_prompt_tokens + t.total_completion_tokens for t in traces]
    costs = [t.total_cost for t in traces]
    tool_counts = [len(t.tool_calls) for t in traces]
    tool_errors = sum(1 for t in traces for tc in t.tool_calls if tc.error)

    return EvalMetrics(
        total=total,
        success=success,
        success_rate=success / total,
        avg_latency_ms=sum(latencies) / len(latencies) if latencies else 0.0,
        avg_tokens=sum(tokens) / total,
        avg_cost=sum(costs) / total,
        avg_tool_calls=sum(tool_counts) / total,
        tool_error_count=tool_errors,
    )

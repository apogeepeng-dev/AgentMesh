"""报告输出（JSON，对应 PROJECT_PLAN §26）。"""

from __future__ import annotations

import json

from app.evaluator.metrics import EvalMetrics


def metrics_to_dict(m: EvalMetrics) -> dict:
    return {
        "total": m.total,
        "success": m.success,
        "success_rate": round(m.success_rate, 4),
        "avg_latency_ms": round(m.avg_latency_ms, 2),
        "avg_tokens": round(m.avg_tokens, 2),
        "avg_cost": round(m.avg_cost, 6),
        "avg_tool_calls": round(m.avg_tool_calls, 2),
        "tool_error_count": m.tool_error_count,
    }


def format_report(m: EvalMetrics) -> str:
    """输出 JSON 报告字符串。"""
    return json.dumps(metrics_to_dict(m), ensure_ascii=False, indent=2)

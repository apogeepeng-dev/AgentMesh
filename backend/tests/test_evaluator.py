"""评估单测：用例加载 + 指标计算 + 报告 + 集成。"""

from __future__ import annotations

import json
from typing import Any

from app.evaluator.cases import EvalCase, load_cases
from app.evaluator.metrics import compute_metrics
from app.evaluator.report import format_report
from app.evaluator.runner import run_case
from app.observability.trace import ToolCallTrace, Trace
from app.runtime.model.client import ModelClient


def test_load_cases() -> None:
    """用例集已升级为「带期望断言」的版本（H 迭代）。

    旧的 `success = 有 final_answer` 定义被 `judge` 取代；
    `load_cases()` 作为兼容别名保留，返回同一批用例。
    """
    cases = load_cases()
    assert len(cases) >= 8
    assert {"qa", "knowledge", "tool", "image", "control"} <= {c.category for c in cases}
    # 每条用例都必须能说清"怎样才算通过"
    assert any(c.expect.must_contain for c in cases)
    assert any(c.expect.must_call_tools for c in cases)


def test_compute_metrics() -> None:
    traces = [
        Trace(
            task_id="t1",
            success=True,
            latency_ms=100.0,
            total_prompt_tokens=100,
            total_completion_tokens=50,
            total_cost=0.001,
            tool_calls=[ToolCallTrace(name="echo")],
        ),
        Trace(
            task_id="t2",
            success=False,
            latency_ms=200.0,
            total_prompt_tokens=200,
            total_completion_tokens=0,
            total_cost=0.0,
            tool_calls=[],
        ),
    ]
    m = compute_metrics(traces)
    assert m.total == 2
    assert m.success == 1
    assert m.success_rate == 0.5
    assert m.avg_latency_ms == 150.0
    assert m.avg_tokens == 175.0
    assert m.avg_tool_calls == 0.5


def test_format_report() -> None:
    m = compute_metrics([Trace(task_id="t1", success=True)])
    report = json.loads(format_report(m))
    assert report["success_rate"] == 1.0


class MockClient(ModelClient):
    def __init__(self, answer: str) -> None:
        self._answer = answer

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"action_type": "finished", "answer": self._answer}
                        )
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        }


async def test_run_case_success() -> None:
    trace = await run_case(
        EvalCase(id="qa-1", category="qa", goal="测试"), MockClient("完成")
    )
    assert trace.success is True
    assert trace.total_completion_tokens == 50

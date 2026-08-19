"""评估运行器：跑用例 → Trace → 指标（对应 §26 方法）。"""

from __future__ import annotations

from collections.abc import Callable

from app.dao.entities import StoredEvent
from app.evaluator.cases import EvalCase
from app.evaluator.metrics import EvalMetrics, compute_metrics
from app.observability.trace import Trace, build_trace
from app.operators.noop import NoopOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.tool.registry import ToolManager

_MODEL_ID = "deepseek-chat"


async def run_case(case: EvalCase, client: ModelClient) -> Trace:
    """跑一条用例，收集 Trace（失败也返回，success=False）。"""
    agent = Agent(
        instructions="你是评估用的助手",
        model=AgentModel(id=_MODEL_ID, provider="mock"),
        client=client,
        tool_manager=ToolManager(),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
    )
    try:
        await agent.run(case.goal)
    except Exception:
        pass  # 失败也收集 trace

    events = agent.event_stream.get_events()
    stored = [
        StoredEvent(
            id=e.id,
            task_id=case.id,
            type=e.type.value,
            data=e.data,
            seq=i + 1,
            timestamp=e.timestamp,
        )
        for i, e in enumerate(events)
    ]
    return build_trace(case.id, stored, model_id=_MODEL_ID)


async def run_eval(
    cases: list[EvalCase],
    client_factory: Callable[[EvalCase], ModelClient],
) -> tuple[list[Trace], EvalMetrics]:
    """跑全部用例，返回 (traces, metrics)。"""
    traces = [await run_case(case, client_factory(case)) for case in cases]
    return traces, compute_metrics(traces)

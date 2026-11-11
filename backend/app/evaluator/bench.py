"""基准运行器：k 次重跑 + 故障注入 + 墙钟延迟。

与 ``agent_runner.run_case`` 的分工：
- 那个负责"跑一次 + 采集判分素材"，是单次语义；
- 这个负责论文口径的重复实验（pass@1 / pass^k）与故障注入。

## 为什么要重复跑 k 次

LLM 有随机性。单次 100% 可能是运气；3 次 `100%/67%/100%` 是完全不同的结论。
τ-bench 的 ``pass^k`` 就是为此定义的：**k 次全部通过**才算这条任务可靠。

## 为什么要故障注入

G（错误分类/重试）与 F（上下文裁剪）写完了，但如果不注入故障，
"实现了重试"永远只是代码，不是结论。这里用包装客户端在第一次调用时注入：

    rate_limit         429（未输出）→ 应重试并最终成功
    fatal_401          401         → 不应重试，任务应失败
    stream_interrupt   先吐一个 chunk 再抛 → 不应重试（否则正文重复）
    context_overflow   context_length_exceeded → 应收紧预算重试一次并成功

## 延迟为什么用墙钟

之前报告里 ``avg_latency_ms`` 一直是 0——因为依赖 trace 聚合，而 trace 里没有可靠的
起止时间。这里直接从"开始 run"到"事件队列结束"计时，包含调度与落库，
更接近用户实际感知，也不依赖任何埋点。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from app.evaluator.agent_runner import _drain, _extract
from app.evaluator.cases import EvalCase
from app.evaluator.judge import CaseVerdict, judge
from app.evaluator.paper_metrics import TaskTrials
from app.runtime.model.client import ModelClient
from app.services.agent_service import AgentService


class InjectedHttpError(Exception):
    """模拟带状态码的上游错误。"""

    def __init__(self, status_code: int, message: str = "") -> None:
        super().__init__(message or f"HTTP {status_code}")
        self.status_code = status_code


class FaultInjectingClient(ModelClient):
    """在**第一次**调用时注入指定故障，之后透传到真实客户端。

    只注入一次是刻意的：要验证的是"重试能不能救回来"，
    如果一直失败那测的就是"最终失败时的行为"了。
    """

    def __init__(self, inner: ModelClient, fault: str) -> None:
        self._inner = inner
        self._fault = fault
        self._fired = False
        # 必须把真实客户端的能力透传出去：Agent 在构造时读这个属性决定流式/非流式
        self.supports_streaming = getattr(inner, "supports_streaming", False)

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        if not self._fired:
            self._fired = True
            if self._fault == "rate_limit":
                raise InjectedHttpError(429, "rate limited")
            if self._fault == "fatal_401":
                raise InjectedHttpError(401, "unauthorized")
            if self._fault == "context_overflow":
                raise InjectedHttpError(
                    400, "This model's maximum context length is 65536 tokens"
                )
            if self._fault == "stream_interrupt":
                # 先吐一个 chunk：这样适配器会标记 emitted=True → 不允许重试
                yield {"choices": [{"index": 0, "delta": {"content": "x"}}]}
                raise InjectedHttpError(503, "connection reset mid-stream")
        async for chunk in self._inner.stream_chat(request):
            yield chunk

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        if not self._fired:
            self._fired = True
            if self._fault:
                raise InjectedHttpError(500, self._fault)
        return await self._inner.chat(request)


@dataclass
class TrialOutcome:
    """一次运行的原始结果（保留 latency 与 status，便于排查）。"""

    passed: bool
    latency_ms: float
    status: str
    steps: int


def _wrap_client(client: ModelClient, fault: str | None) -> ModelClient:
    return FaultInjectingClient(client, fault) if fault else client


async def run_trial(case: EvalCase, service: AgentService) -> CaseVerdict:
    """跑一次，返回判分结论。延迟用墙钟测。"""
    started = time.monotonic()
    try:
        task = await service.create_task(case.goal)
        await service.run_task(task.id)
        events = await _drain(service.get_queue(task.id))
        wall_ms = (time.monotonic() - started) * 1000.0
    except Exception as exc:  # noqa: BLE001 - 运行失败也要产出一个可判分的结论
        wall_ms = (time.monotonic() - started) * 1000.0
        from app.evaluator.judge import CaseRun

        return judge(
            CaseRun(
                case=case,
                answer="",
                status="error",
                error=str(exc),
                latency_ms=wall_ms,
            )
        )

    stored = await service.replay(task.id, 0)
    answer, tools, steps, has_image = _extract(
        [{"type": e.type, "data": e.data} for e in stored]
    )
    if not answer:
        live_answer, live_tools, live_steps, live_image = _extract(events)
        answer = answer or live_answer
        tools = tools or live_tools
        steps = steps or live_steps
        has_image = has_image or live_image

    task_after = await service.get_task(task.id)
    status = task_after.status.value if task_after is not None else "unknown"
    trace = await service.get_trace(task.id)

    from app.evaluator.judge import CaseRun

    return judge(
        CaseRun(
            case=case,
            answer=answer,
            status=status,
            tools=tools,
            steps=steps,
            has_image=has_image,
            # 墙钟优先：trace 的 latency 不可靠（曾长期为 0）
            latency_ms=wall_ms,
            tokens=(
                trace.total_prompt_tokens + trace.total_completion_tokens if trace else 0
            ),
            prompt_tokens=trace.total_prompt_tokens if trace else 0,
            completion_tokens=trace.total_completion_tokens if trace else 0,
            cost=trace.total_cost if trace else 0.0,
        )
    )


async def run_task_trials(
    case: EvalCase,
    service_factory: Any,
    *,
    trials: int = 1,
) -> TaskTrials:
    """对一条任务跑 ``trials`` 次（每次用**新的** service，避免状态串味）。

    ``service_factory(case)`` 返回一个已配置好（模型/工作流/故障注入）的 AgentService。
    """
    verdicts: list[CaseVerdict] = []
    for _ in range(max(1, trials)):
        service = service_factory(case)
        verdicts.append(await run_trial(case, service))
    return TaskTrials(
        case_id=case.id,
        category=case.category,
        difficulty=case.difficulty,
        verdicts=verdicts,
        expected_tools=case.expected_tools or case.expect.must_call_tools,
        optimal_steps=case.optimal_steps,
        fault=case.fault,
    )

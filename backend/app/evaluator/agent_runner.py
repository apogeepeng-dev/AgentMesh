"""Agent 评测运行器：走**产品链路**（`AgentService`）跑用例并采集判分素材。

为什么不复用旧的 `evaluator/runner.py`：那里是直接 new 一个裸 `Agent`，
既没有工具注册、也没有 workflow 选路、更没走事件落库。
评测一个"不存在的链路"得到的数字没有意义——用户看到的是产品行为，就该测产品行为。

采集口径（都来自 durable 事件，不另记一份状态）：
- ``answer``：最后一条 ``final_answer``；
- ``tools``：全部 ``tool_call`` 的名字（按序，含重复）；
- ``steps``：``assistant_message`` 条数（近似"模型轮数"）；
- ``status``：任务终态；
- token/cost/latency：由 ``get_trace`` 从同一批事件聚合。
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.evaluator.cases import EvalCase
from app.evaluator.judge import CaseRun
from app.services.agent_service import AgentService


async def _drain(queue: Any) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        item = await queue.get()
        if item is None:
            return events
        events.append(item)


def _extract(events: list[dict[str, Any]]) -> tuple[str, list[str], int, bool]:
    answer = ""
    tools: list[str] = []
    steps = 0
    has_image = False
    for event in events:
        etype = event.get("type")
        data = event.get("data") or {}
        if etype == "final_answer":
            answer = str(data.get("content") or "")
        elif etype == "tool_call":
            tools.append(str(data.get("name") or ""))
        elif etype == "assistant_message":
            steps += 1
        elif etype == "environment_input" and data.get("type") == "screenshot":
            # 有截图事件 = 真的产出了一张图（而不是答案里提了一嘴"图片"）
            has_image = True
    return answer, tools, steps, has_image


async def run_case(case: EvalCase, service: AgentService) -> CaseRun:
    """跑一条用例，返回判分素材（不判分——判分是 judge 的事）。"""
    try:
        task = await service.create_task(case.goal)
    except Exception as exc:  # pragma: no cover - 建任务都失败说明环境坏了
        return CaseRun(case=case, answer="", status="error", error=str(exc))

    try:
        await service.run_task(task.id)
        events = await _drain(service.get_queue(task.id))
    except Exception as exc:
        return CaseRun(case=case, answer="", status="error", error=str(exc))

    stored = await service.replay(task.id, 0)
    answer, tools, steps, has_image = _extract(
        [
            {"type": e.type, "data": e.data}
            for e in stored
        ]
    )
    # 兜底：若 durable 里没有 final_answer（例如被中止），用实时事件补
    if not answer:
        live_answer, live_tools, live_steps, live_image = _extract(events)
        answer = answer or live_answer
        tools = tools or live_tools
        steps = steps or live_steps
        has_image = has_image or live_image

    task_after = await service.get_task(task.id)
    status = task_after.status.value if task_after is not None else "unknown"

    trace = await service.get_trace(task.id)
    return CaseRun(
        case=case,
        answer=answer,
        status=status,
        tools=tools,
        steps=steps,
        has_image=has_image,
        latency_ms=trace.latency_ms if trace else None,
        tokens=(
            trace.total_prompt_tokens + trace.total_completion_tokens if trace else 0
        ),
        prompt_tokens=trace.total_prompt_tokens if trace else 0,
        completion_tokens=trace.total_completion_tokens if trace else 0,
        cost=trace.total_cost if trace else 0.0,
    )


async def run_cases(cases: list[EvalCase], service: AgentService) -> list[CaseRun]:
    """顺序跑（不并发）：串行更容易归因，也避免把模型限流打满。"""
    runs: list[CaseRun] = []
    for case in cases:
        runs.append(await run_case(case, service))
    return runs


def split_by_capability(
    cases: list[EvalCase], capabilities: set[str]
) -> tuple[list[EvalCase], list[EvalCase]]:
    """按能力拆分：能跑的 / 该跳过的。

    跳过必须**记账并说明原因**——把"没配知识库"算成失败是最常见的美化/丑化口径错误。
    """
    runnable: list[EvalCase] = []
    skipped: list[EvalCase] = []
    for case in cases:
        if all(need in capabilities for need in case.requires):
            runnable.append(case)
        else:
            skipped.append(case)
    return runnable, skipped


async def wait_for_task(service: AgentService, task_id: str, timeout: float = 120.0) -> None:
    """轮询等待任务进入终态（供脚本层使用；测试里更常用直接 drain）。"""
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        task = await service.get_task(task_id)
        if task is not None and task.status.value in {"finished", "error", "aborted"}:
            return
        await asyncio.sleep(0.05)

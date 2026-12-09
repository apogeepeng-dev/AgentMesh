"""MCP-Atlas 逐任务运行器。

设计纪律：

- **每题只暴露 `ENABLED_TOOLS`**：工具少了/多了都会让工具选对率失真；
- **每题新建 AgentService**：避免上一题的工具调用/记忆串味；
- **判分与运行分离**：运行只负责采集答案、工具调用、token、延迟；
  判分由 ``ClaimsJudge`` 和 ``metrics`` 消费同一份结果，报告与日志不会各说各话；
- **跳过不是失败**：缺 server/key 的任务写一条 ``skipped`` 记录，单独记账；
- **先落盘再渲染**：每条 trial 跑完立即 append 到 ``results.jsonl``，
  崩溃/中断后可以用 ``--resume`` 续跑。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.dao.entities import TaskStatus
from app.dao.factory import InMemoryDAOFactory
from app.evaluator.mcp_atlas.claims import ClaimCoverage, ClaimsJudge, ClaimVerdict
from app.evaluator.mcp_atlas.metrics import (
    ToolCallRecord,
    compute_tool_metrics,
)
from app.evaluator.mcp_atlas.sandbox import (
    MCPAtlasSandboxClient,
    StaticToolManager,
    build_tools_for_task,
    is_transport_error,
    tool_name_to_server,
)
from app.runtime.model.client import ModelClient
from app.runtime.model.resolver import create_client
from app.runtime.tool.base import Tool
from app.services.agent_service import AgentService


@dataclass
class RunConfig:
    """一次评测的运行参数。"""

    model: str
    judge_model: str
    trials: int = 1
    pass_threshold: float = 0.75
    max_tool_calls: int = 100
    max_steps: int = 40
    task_timeout: float = 300.0
    concurrency: int = 2
    temperature: float = 0.0
    context_compaction: bool = False
    strict: bool = False


@dataclass
class PreparedTask:
    """预检后的任务：工具已构造好，跨 trial 复用。"""

    task: dict[str, Any]
    tools: dict[str, Tool]
    schemas: dict[str, dict[str, Any]]
    missing_tools: list[str] = field(default_factory=list)

    @property
    def task_id(self) -> str:
        return str(self.task.get("id"))

    @property
    def servers(self) -> list[str]:
        return [str(item) for item in self.task.get("servers") or []]

    @property
    def enabled_tools(self) -> list[str]:
        return [str(item) for item in self.task.get("enabled_tools") or []]

    @property
    def oracle_calls(self) -> list[dict[str, Any]]:
        return list((self.task.get("oracle") or {}).get("tool_calls") or [])

    @property
    def oracle_tools(self) -> list[str]:
        return [str(call.get("tool")) for call in self.oracle_calls]

    @property
    def oracle_servers(self) -> list[str]:
        return sorted({tool_name_to_server(tool) for tool in self.oracle_tools})

    @property
    def critical_missing_tools(self) -> list[str]:
        """Oracle 轨迹用到、但沙箱里不存在的工具——这些任务不能用于工具指标。"""
        return [tool for tool in self.oracle_tools if tool not in self.tools]


def prepare_task(
    task: dict[str, Any],
    sandbox_tools: dict[str, dict[str, Any]],
    client: MCPAtlasSandboxClient,
) -> PreparedTask:
    tools, missing = build_tools_for_task(task, sandbox_tools, client)
    schemas = {name: tool.parameters for name, tool in tools.items()}
    return PreparedTask(task=task, tools=tools, schemas=schemas, missing_tools=missing)


def _stored_events(events: list[Any]) -> list[dict[str, Any]]:
    return [
        {"type": str(getattr(event, "type", "")), "data": getattr(event, "data", {}) or {}}
        for event in events
    ]


def collect_run(
    events: list[dict[str, Any]],
) -> tuple[str, int, list[ToolCallRecord], dict[str, Any]]:
    """从事件流采集答案、步数、工具调用与额外标记。"""
    answer = ""
    steps = 0
    calls_by_id: dict[str, ToolCallRecord] = {}
    ordered: list[ToolCallRecord] = []
    flags: dict[str, Any] = {
        "context_truncated": False,
        "context_compaction_failed": False,
    }

    for event in events:
        etype = event.get("type")
        data = event.get("data") or {}
        if etype == "final_answer":
            answer = str(data.get("content") or "")
        elif etype == "assistant_message":
            steps += 1
        elif etype == "system":
            kind = data.get("event")
            if kind == "context_compacted":
                flags["context_truncated"] = True
            elif kind == "context_compaction_failed":
                flags["context_compaction_failed"] = True
        elif etype == "tool_call":
            record = ToolCallRecord(
                name=str(data.get("name") or ""),
                arguments=data.get("arguments") or {},
                step=len(ordered) + 1,
            )
            call_id = str(data.get("id") or "")
            if call_id:
                calls_by_id[call_id] = record
            ordered.append(record)
        elif etype == "tool_result":
            call_id = str(data.get("tool_call_id") or "")
            record = calls_by_id.get(call_id)
            if record is None:
                continue
            result = data.get("result")
            record.result_ok = bool(data.get("ok"))
            record.error = data.get("error")
            record.result_excerpt = str(result)[:500] if result is not None else ""
            record.execution_time_ms = data.get("execution_time_ms")

    return answer, steps, ordered, flags


#: 环境级失败：不是模型选错工具/参数，而是外部服务被限流、反爬或临时不可用。
_ENV_ERROR_MARKERS = (
    "bot detection",
    "rate limit",
    "too many requests",
    "temporarily unavailable",
    "could not resolve host",
    "network is unreachable",
)


def _tool_error_flags(calls: list[ToolCallRecord]) -> tuple[int, int, int]:
    """返回 (业务错误数, server 不可用数, 环境错误数)。

    三类分开的理由：业务错误（坏参数导致 500）是模型行为；
    server 不可用/被反爬是环境噪声，不能算进模型失败。
    """
    tool_errors = 0
    server_unavailable = 0
    environment_errors = 0
    for call in calls:
        text = f"{call.error or ''} {call.result_excerpt or ''}"
        lowered = text.lower()
        if (
            "is unavailable for this sample" in text
            or "transport error" in lowered
            or is_transport_error(text)
        ):
            server_unavailable += 1
        elif any(marker in lowered for marker in _ENV_ERROR_MARKERS):
            environment_errors += 1
        elif call.result_ok is False or text.strip().startswith("Error calling tool"):
            tool_errors += 1
    return tool_errors, server_unavailable, environment_errors


async def _wait_task_done(
    service: AgentService, task_id: str, timeout: float
) -> bool:
    """轮询任务状态，直到不再是 RUNNING。返回是否在超时前结束。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        task = await service.get_task(task_id)
        if task is not None and task.status != TaskStatus.RUNNING:
            return True
        await asyncio.sleep(0.2)
    return False


async def run_trial(
    prepared: PreparedTask,
    *,
    trial: int,
    config: RunConfig,
    judge: ClaimsJudge,
    trial_client_factory: Callable[[Any], ModelClient] = create_client,
) -> dict[str, Any]:
    """跑一条任务的一次 trial，返回可落盘的结果字典。"""
    service = AgentService(
        InMemoryDAOFactory(),
        client_factory=trial_client_factory,
        enable_builtin_tools=False,
        workflow="off",
        dynamic_workflow="off",
        delegation=False,
        mcp_manager=StaticToolManager(prepared.tools),
        context_compaction=config.context_compaction,
    )
    started = time.monotonic()
    timeout = False
    run_error: str | None = None
    answer = ""
    events: list[dict[str, Any]] = []
    task_id = ""

    try:
        task = await service.create_task(prepared.task["prompt"], model_id=config.model)
        task_id = task.id
        # run_task 只做构建并启动后台 AgentSession，立即返回；必须等状态落库，
        # 否则会在 Agent 还在调工具时就采集到半截结果（实测 9 次工具调用后
        # 只等了 10s，任务被判成 running/no_answer）。
        await service.run_task(task.id)
        remaining = max(1.0, config.task_timeout - (time.monotonic() - started))
        finished = await _wait_task_done(service, task.id, remaining)
        if not finished:
            timeout = True
            run_error = f"task_timeout({config.task_timeout}s)"
            with contextlib.suppress(Exception):
                await service.stop_task(task.id)
            # 给后台会话一点时间把中止状态与事件落库。
            await _wait_task_done(service, task.id, 10)
    except Exception as exc:  # noqa: BLE001 - 运行失败也要产出可判分结果
        run_error = f"{type(exc).__name__}: {exc}"
    wall_ms = (time.monotonic() - started) * 1000.0

    # 持久化事件是唯一事实源：实时队列只服务 SSE，评测不需要和它抢消费。
    if task_id:
        try:
            stored = await service.replay(task_id, 0)
            if stored:
                events = _stored_events(stored)
        except Exception:  # noqa: BLE001
            pass

    answer, steps, calls, flags = collect_run(events)
    task_after = await service.get_task(task_id) if task_id else None
    status = task_after.status.value if task_after is not None else "unknown"
    trace = await service.get_trace(task_id) if task_id else None

    tool_metrics = compute_tool_metrics(
        calls,
        list(prepared.task.get("oracle", {}).get("tool_sequence") or []),
        prepared.enabled_tools,
        prepared.schemas,
        oracle_calls=list(prepared.task.get("oracle", {}).get("tool_calls") or []),
    )
    tool_errors, server_unavailable, environment_errors = _tool_error_flags(calls)

    claims = list(prepared.task.get("claims") or [])
    if not (answer or "").strip():
        # 空答案一定是 0 分；不必花 judge 调用（也避免 judge 把空串误判成
        # “部分覆盖”）。verdict 仍保留，报告里能看到每条 claim 都没覆盖。
        coverage = ClaimCoverage(
            verdicts=[
                ClaimVerdict(claim=claim, outcome="not_fulfilled", score=0.0)
                for claim in claims
            ],
            coverage_score=0.0,
            passed=False,
            threshold=config.pass_threshold,
        )
        judge_error = None
    else:
        try:
            coverage = await judge.judge_answer(
                claims,
                answer,
                pass_threshold=config.pass_threshold,
            )
        except Exception as exc:  # noqa: BLE001 - 判分失败不能吞掉运行结果
            coverage = None
            judge_error = f"{type(exc).__name__}: {exc}"
        else:
            judge_error = None

    result: dict[str, Any] = {
        "task_id": prepared.task_id,
        "trial": trial,
        "model": config.model,
        "judge_model": config.judge_model,
        "prompt": prepared.task.get("prompt"),
        "answer": answer,
        "status": status,
        "error": run_error,
        "timeout": timeout,
        "skipped": False,
        "servers": prepared.servers,
        "oracle_servers": prepared.oracle_servers,
        "enabled_tools": prepared.enabled_tools,
        "missing_enabled_tools": prepared.missing_tools,
        "critical_missing_tools": prepared.critical_missing_tools,
        "steps": steps,
        "latency_ms": wall_ms,
        "prompt_tokens": getattr(trace, "total_prompt_tokens", 0) if trace else 0,
        "completion_tokens": getattr(trace, "total_completion_tokens", 0)
        if trace
        else 0,
        "cost": getattr(trace, "total_cost", 0.0) if trace else 0.0,
        "tool_calls": [
            {
                "step": call.step,
                "name": call.name,
                "arguments": call.arguments,
                "ok": call.result_ok,
                "error": call.error,
                "result_excerpt": call.result_excerpt,
                "execution_time_ms": call.execution_time_ms,
            }
            for call in calls
        ],
        "tool_metrics": tool_metrics,
        "tool_error_count": tool_errors,
        "server_unavailable_count": server_unavailable,
        "environment_error_count": environment_errors,
        # 传输层/环境错误不是模型失败：报告里单列，不混进失败归因。
        "infra_error": (server_unavailable + environment_errors) > 0,
        "max_tool_calls_hit": len(calls) >= config.max_tool_calls,
        "max_steps_hit": (
            config.max_steps > 0
            and steps >= config.max_steps
            and not (answer or "").strip()
        ),
        "context_truncated": flags["context_truncated"],
        "context_compaction_failed": flags["context_compaction_failed"],
        "claims": (
            {
                "coverage_score": coverage.coverage_score,
                "passed": coverage.passed,
                "threshold": coverage.threshold,
                "prompt_tokens": coverage.prompt_tokens,
                "completion_tokens": coverage.completion_tokens,
                "verdicts": [
                    {
                        "claim": item.claim,
                        "outcome": item.outcome,
                        "score": item.score,
                        "justification": item.justification,
                        "parse_error": item.parse_error,
                    }
                    for item in coverage.verdicts
                ],
            }
            if coverage is not None
            else None
        ),
        "judge_error": judge_error,
    }
    return result


def skipped_result(
    prepared: PreparedTask,
    *,
    reason: str,
    config: RunConfig,
) -> dict[str, Any]:
    return {
        "task_id": prepared.task_id,
        "trial": 0,
        "model": config.model,
        "judge_model": config.judge_model,
        "prompt": prepared.task.get("prompt"),
        "answer": "",
        "status": "skipped",
        "error": None,
        "timeout": False,
        "skipped": True,
        "skip_reason": reason,
        "servers": prepared.servers,
        "oracle_servers": prepared.oracle_servers,
        "enabled_tools": prepared.enabled_tools,
        "missing_enabled_tools": prepared.missing_tools,
        "critical_missing_tools": prepared.critical_missing_tools,
        "steps": 0,
        "latency_ms": 0.0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cost": 0.0,
        "tool_calls": [],
        "tool_metrics": None,
        "tool_error_count": 0,
        "server_unavailable_count": 0,
        "environment_error_count": 0,
        "infra_error": False,
        "max_tool_calls_hit": False,
        "max_steps_hit": False,
        "context_truncated": False,
        "context_compaction_failed": False,
        "claims": None,
        "judge_error": None,
    }


async def run_all(
    prepared: list[PreparedTask],
    *,
    config: RunConfig,
    judge: ClaimsJudge,
    results_path: Path,
    resume: bool = False,
    trial_client_factory: Callable[[Any], ModelClient] = create_client,
) -> list[dict[str, Any]]:
    """跑完所有任务，逐条 append 落盘。"""
    done: set[tuple[str, int]] = set()
    results_path.parent.mkdir(parents=True, exist_ok=True)
    if resume and results_path.exists():
        with results_path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                done.add((str(item.get("task_id")), int(item.get("trial") or 0)))

    semaphore = asyncio.Semaphore(max(1, config.concurrency))
    lock = asyncio.Lock()
    results: list[dict[str, Any]] = []

    async def _one(prepared_task: PreparedTask, trial: int) -> None:
        key = (prepared_task.task_id, trial)
        if key in done:
            return
        async with semaphore:
            try:
                result = await run_trial(
                    prepared_task,
                    trial=trial,
                    config=config,
                    judge=judge,
                    trial_client_factory=trial_client_factory,
                )
            except Exception as exc:  # noqa: BLE001 - 单任务失败不拖垮整批
                result = skipped_result(
                    prepared_task, reason=f"runner_error: {exc}", config=config
                )
                result["skipped"] = False
                result["status"] = "error"
                result["error"] = f"{type(exc).__name__}: {exc}"
        async with lock:
            results.append(result)
            with results_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(result, ensure_ascii=False) + "\n")

    await asyncio.gather(
        *(
            _one(prepared_task, trial)
            for prepared_task in prepared
            for trial in range(1, config.trials + 1)
        )
    )
    return results

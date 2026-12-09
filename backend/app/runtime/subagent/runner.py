"""SubagentRunner：构建并运行一个隔离子 Agent。"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from app.operators.noop import NoopOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.memory.token_budget import TokenBudget
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.model.resolver import resolve_model
from app.runtime.subagent.events import SubagentEventBridge
from app.runtime.subagent.specs import SubagentSpec
from app.runtime.tool.base import Tool
from app.runtime.tool.registry import ToolManager

ToolProvider = Callable[[str], Tool | None]
ClientFactory = Callable[[AgentModel], ModelClient]
ApprovalAttacher = Callable[[Agent], None]


@dataclass
class SubagentResult:
    """子 Agent 的执行结果（父 Agent 只拿摘要，不拿完整 transcript）。"""

    role: str
    span_id: str
    summary: str = ""
    ok: bool = True
    error: str | None = None
    tool_calls: int = 0
    duration_ms: float = 0.0


class SubagentRunner:
    """按 ``SubagentSpec`` 构造一个独立 Agent 并运行。"""

    def __init__(
        self,
        *,
        parent_event_stream: EventStreamProcessor,
        parent_task_id: str,
        tool_provider: ToolProvider,
        tool_names: tuple[str, ...],
        client_factory: ClientFactory,
        default_model_id: str,
        default_max_iterations: int = 8,
        approval_attacher: ApprovalAttacher | None = None,
        enable_summary_compaction: bool = False,
        compaction_max_chars: int = 2000,
        context_window_override: int | None = None,
        should_abort: Callable[[], bool] | None = None,
    ) -> None:
        self.parent_event_stream = parent_event_stream
        self.parent_task_id = parent_task_id
        self._tool_provider = tool_provider
        self._tool_names = tuple(tool_names)
        self._client_factory = client_factory
        self._default_model_id = default_model_id
        self._default_max_iterations = default_max_iterations
        self._approval_attacher = approval_attacher
        self._enable_summary_compaction = enable_summary_compaction
        self._compaction_max_chars = compaction_max_chars
        self._context_window_override = context_window_override
        self._should_abort = should_abort
        self._active: dict[str, Agent] = {}

    async def run(
        self,
        spec: SubagentSpec,
        prompt: str,
        *,
        tool_allowlist: list[str] | None = None,
    ) -> SubagentResult:
        span_id = f"sub-{uuid.uuid4().hex[:8]}"
        model_id = spec.model_id or self._default_model_id
        started = time.monotonic()

        self.parent_event_stream.create_event(
            EventType.SYSTEM,
            {
                "event": "subagent_started",
                "span_id": span_id,
                "role": spec.role,
                "task": prompt[:500],
                "model": model_id,
            },
        )

        child_stream = EventStreamProcessor()
        bridge = SubagentEventBridge(
            self.parent_event_stream, span_id=span_id, role=spec.role
        )
        child_stream.subscribe(bridge.forward)

        try:
            model = resolve_model(model_id)
            client = self._client_factory(model)
            tool_manager = self._build_tool_manager(spec, tool_allowlist)
            agent = Agent(
                instructions=spec.instructions,
                model=model,
                client=client,
                tool_manager=tool_manager,
                operator=NoopOperator(),
                event_stream=child_stream,
                max_iterations=spec.max_iterations or self._default_max_iterations,
                # 子 Agent 的 hook 事件不重复发：Trace 看语义事件即可
                enable_hook_events=False,
                enable_summary_compaction=self._enable_summary_compaction,
                compaction_max_chars=self._compaction_max_chars,
                token_budget=(
                    TokenBudget(context_window=int(self._context_window_override))
                    if self._context_window_override is not None
                    else None
                ),
            )
            if self._approval_attacher is not None:
                self._approval_attacher(agent)
            self._active[span_id] = agent

            if self._should_abort is not None and self._should_abort():
                raise RuntimeError("父任务已中止，子 Agent 未启动")
            summary = await agent.run(prompt)
            ok = not agent.controller.is_aborted
            error = None if ok else "子 Agent 被中止"
        except Exception as exc:  # noqa: BLE001 - 子 Agent 失败要变成父 Agent 可见的数据
            summary = ""
            ok = False
            error = f"{type(exc).__name__}: {exc}"
        finally:
            self._active.pop(span_id, None)

        duration_ms = round((time.monotonic() - started) * 1000, 3)
        tool_calls = sum(
            1
            for event in child_stream.get_events()
            if event.type == EventType.TOOL_CALL
        )
        self.parent_event_stream.create_event(
            EventType.SYSTEM,
            {
                "event": "subagent_finished",
                "span_id": span_id,
                "role": spec.role,
                "ok": ok,
                "duration_ms": duration_ms,
                "tool_calls": tool_calls,
                "summary_chars": len(summary),
                "error": error,
            },
        )
        return SubagentResult(
            role=spec.role,
            span_id=span_id,
            summary=summary,
            ok=ok,
            error=error,
            tool_calls=tool_calls,
            duration_ms=duration_ms,
        )

    def _build_tool_manager(
        self,
        spec: SubagentSpec,
        tool_allowlist: list[str] | None,
    ) -> ToolManager:
        manager = ToolManager()
        if tool_allowlist is not None:
            names = tuple(tool_allowlist)
        elif spec.allowed_tools is not None:
            names = spec.allowed_tools
        else:
            names = self._tool_names

        seen: set[str] = set()
        for name in names:
            if name in seen or name not in self._tool_names:
                continue
            seen.add(name)
            tool = self._tool_provider(name)
            if tool is not None:
                manager.add_tool(tool)
        return manager

    def set_should_abort(self, callback: Callable[[], bool] | None) -> None:
        self._should_abort = callback

    def abort(self) -> None:
        """中止所有正在运行的子 Agent（父任务停止时调用）。"""
        for agent in list(self._active.values()):
            try:
                agent.abort()
            except Exception:  # noqa: BLE001 - 中止清理不能反向拖垮父任务
                pass

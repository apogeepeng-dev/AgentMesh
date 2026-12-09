"""DelegationService：主 Agent 的 delegation 工具集。

对标 Claude Code 的 Task 工具 / DeepSeek harness 的 planner-executor：
- 主 Agent 通过 ``delegate_task`` 派发一个子任务；
- 通过 ``delegate_parallel`` 并行派发多个独立子任务；
- 子 Agent 有独立上下文，只返回摘要；
- 有总数量/并发上限，且子 Agent 默认不能再 delegation（防递归）。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from app.runtime.event.bus import EventStreamProcessor
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.subagent.runner import SubagentResult, SubagentRunner
from app.runtime.subagent.specs import (
    DEFAULT_SUBAGENT_SPECS,
    SubagentSpec,
    get_subagent_spec,
)
from app.runtime.tool.base import Tool

ToolProvider = Callable[[str], Tool | None]
ClientFactory = Callable[[AgentModel], ModelClient]
ApprovalAttacher = Callable[[object], None]


def build_delegation_hint(catalog: dict[str, SubagentSpec] | None = None) -> str:
    roles = ", ".join(sorted((catalog or DEFAULT_SUBAGENT_SPECS).keys()))
    return (
        "\n\n## Delegation\n"
        "You are the lead agent. For a complex task that needs multiple independent "
        "workstreams (architecture, implementation, testing, review, research), first "
        "plan, then call `delegate_task` or `delegate_parallel`. Subagents have isolated "
        "context and return a summary; give them only the context they need. Do not "
        "delegate trivial single-step work. Available roles: "
        f"{roles}.\n"
        "Synthesize the subagent results into one coherent final answer. Use Markdown "
        "with clear sections, blank lines between paragraphs, and GFM pipe tables "
        "(with a |---| separator row) for tabular data; do not dump subagent reports "
        "verbatim and do not squeeze everything into one line."
    )


class DelegationService:
    """一次任务内的 delegation 会话。"""

    def __init__(
        self,
        *,
        parent_event_stream: EventStreamProcessor,
        parent_task_id: str,
        tool_provider: ToolProvider,
        tool_names: tuple[str, ...],
        client_factory: ClientFactory,
        default_model_id: str,
        max_subagents: int = 4,
        max_parallel: int = 3,
        default_max_iterations: int = 8,
        approval_attacher: ApprovalAttacher | None = None,
        enable_summary_compaction: bool = False,
        compaction_max_chars: int = 2000,
        context_window_override: int | None = None,
        should_abort: Callable[[], bool] | None = None,
        catalog: dict[str, SubagentSpec] | None = None,
        require_delegation: bool = False,
    ) -> None:
        self._catalog = dict(catalog or DEFAULT_SUBAGENT_SPECS)
        self._max_subagents = max(1, max_subagents)
        self._max_parallel = max(1, max_parallel)
        self._count = 0
        #: 复杂任务硬约束：主 Agent 想直接 finish 时，若还没 delegation 就提醒它
        self._require_delegation = require_delegation
        self._used = False
        self._semaphore = asyncio.Semaphore(self._max_parallel)
        self._should_abort = should_abort
        self._runner = SubagentRunner(
            parent_event_stream=parent_event_stream,
            parent_task_id=parent_task_id,
            tool_provider=tool_provider,
            tool_names=tool_names,
            client_factory=client_factory,
            default_model_id=default_model_id,
            default_max_iterations=default_max_iterations,
            approval_attacher=approval_attacher,  # type: ignore[arg-type]
            enable_summary_compaction=enable_summary_compaction,
            compaction_max_chars=compaction_max_chars,
            context_window_override=context_window_override,
            should_abort=should_abort,
        )

    # ---- 工具 ----
    def tools(self) -> list[Tool]:
        roles = sorted(self._catalog)
        return [
            Tool(
                name="delegate_task",
                description=(
                    "把一个独立的子任务派发给子 Agent。子 Agent 有独立上下文，"
                    "只返回摘要。适合架构/实现/测试/评审/检索等可并行或可隔离的工作。"
                    "不要用它处理单步小事。"
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "role": {
                            "type": "string",
                            "enum": roles,
                            "description": "子 Agent 角色",
                        },
                        "prompt": {
                            "type": "string",
                            "description": "子任务说明；只传必要上下文和期望产物",
                        },
                        "tools": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "可选：限制子 Agent 可用的工具名",
                        },
                    },
                    "required": ["role", "prompt"],
                },
                function=self._delegate_task,
            ),
            Tool(
                name="delegate_parallel",
                description=(
                    "并行派发多个互不依赖的子任务。"
                    "有依赖关系的任务请分轮调用 delegate_task。"
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "tasks": {
                            "type": "array",
                            "maxItems": self._max_subagents,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "role": {"type": "string", "enum": roles},
                                    "prompt": {"type": "string"},
                                    "tools": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                    "depends_on": {
                                        "type": "array",
                                        "items": {"type": "integer"},
                                        "description": "依赖的任务下标（0-based），用于 DAG",
                                    },
                                },
                                "required": ["role", "prompt"],
                            },
                        }
                    },
                    "required": ["tasks"],
                },
                function=self._delegate_parallel,
            ),
        ]

    async def _delegate_task(
        self,
        role: str,
        prompt: str,
        tools: list[str] | None = None,
    ) -> str:
        spec = self._resolve(role)
        if spec is None:
            return self._unknown_role(role)
        if self._should_abort is not None and self._should_abort():
            return "错误：父任务已中止，未派发子 Agent。"
        self._used = True
        if self._count >= self._max_subagents:
            return (
                f"错误：子 Agent 数量已达上限 {self._max_subagents}。"
                "请基于已有结果继续，或直接给出最终答案。"
            )

        self._count += 1
        result = await self._runner.run(
            spec, prompt, tool_allowlist=self._normalize_tools(tools)
        )
        if not result.ok:
            return f"子 Agent [{role}] 失败：{result.error}"
        return (
            f"子 Agent [{role}] 完成（{result.duration_ms:.0f}ms，"
            f"{result.tool_calls} 次工具调用）：\n{result.summary}"
        )

    async def _delegate_parallel(self, tasks: list[dict]) -> str:
        if not isinstance(tasks, list) or not tasks:
            return "错误：tasks 必须是非空数组。"
        if self._count + len(tasks) > self._max_subagents:
            return (
                f"错误：本次并行任务数 {len(tasks)} 加上已用数量 {self._count} "
                f"超过上限 {self._max_subagents}。请减少任务数或分轮调用。"
            )
        if self._should_abort is not None and self._should_abort():
            return "错误：父任务已中止，未派发子 Agent。"

        prepared: list[tuple[SubagentSpec, str, list[str] | None, list[int]]] = []
        for index, task in enumerate(tasks):
            if not isinstance(task, dict):
                return "错误：tasks 的每一项必须是对象。"
            role = str(task.get("role") or "")
            prompt = str(task.get("prompt") or "")
            if not role or not prompt:
                return "错误：每个 task 都需要 role 和 prompt。"
            spec = self._resolve(role)
            if spec is None:
                return self._unknown_role(role)

            raw_deps = task.get("depends_on")
            depends_on: list[int] = []
            if isinstance(raw_deps, list):
                for dep in raw_deps:
                    if not isinstance(dep, int) or isinstance(dep, bool):
                        return f"错误：task[{index}].depends_on 必须是整数下标。"
                    if dep < 0 or dep >= len(tasks) or dep == index:
                        return f"错误：task[{index}].depends_on 下标非法: {dep}"
                    depends_on.append(dep)
            prepared.append(
                (
                    spec,
                    prompt,
                    self._normalize_tools(task.get("tools")),
                    depends_on,
                )
            )

        cycle_error = self._validate_dag([item[3] for item in prepared])
        if cycle_error is not None:
            return cycle_error

        self._used = True
        self._count += len(prepared)
        results: dict[int, SubagentResult | BaseException] = {}
        pending = set(range(len(prepared)))

        async def run_one(index: int):
            spec, prompt, tools, deps = prepared[index]
            dependency_text = ""
            if deps:
                blocks: list[str] = []
                for dep_index in deps:
                    dep_result = results[dep_index]
                    if isinstance(dep_result, BaseException):
                        blocks.append(
                            f"### 依赖任务 {dep_index} 失败："
                            f"{type(dep_result).__name__}: {dep_result}"
                        )
                    elif not dep_result.ok:
                        blocks.append(
                            f"### 依赖任务 {dep_index} 失败：{dep_result.error}"
                        )
                    else:
                        blocks.append(
                            f"### 依赖任务 {dep_index}（{dep_result.role}）\n"
                            f"{dep_result.summary}"
                        )
                dependency_text = "\n\n依赖任务结果（供参考）：\n" + "\n\n".join(blocks)

            async with self._semaphore:
                return await self._runner.run(
                    spec,
                    prompt + dependency_text,
                    tool_allowlist=tools,
                )

        # 按依赖分波执行：同一波内并行，波与波之间串行
        while pending:
            ready = [
                index
                for index in sorted(pending)
                if all(dep in results for dep in prepared[index][3])
            ]
            if not ready:  # pragma: no cover - _validate_dag 已拦住
                return "错误：任务依赖无法调度（可能存在循环）。"
            wave = await asyncio.gather(
                *(run_one(index) for index in ready), return_exceptions=True
            )
            for index, result in zip(ready, wave, strict=False):
                results[index] = result
                pending.discard(index)

        blocks: list[str] = []
        for index, (spec, _prompt, _tools, _deps) in enumerate(prepared):
            result = results[index]
            if isinstance(result, BaseException):
                blocks.append(f"### {spec.role}\n失败：{type(result).__name__}: {result}")
            elif not result.ok:
                blocks.append(f"### {spec.role}\n失败：{result.error}")
            else:
                blocks.append(
                    f"### {spec.role}（{result.duration_ms:.0f}ms，"
                    f"{result.tool_calls} 次工具调用）\n{result.summary}"
                )
        return "\n\n".join(blocks)

    @staticmethod
    def _validate_dag(dependencies: list[list[int]]) -> str | None:
        """检测依赖环；返回错误字符串或 None。"""
        state = [0] * len(dependencies)

        def visit(index: int) -> None:
            if state[index] == 1:
                raise ValueError("循环依赖")
            if state[index] == 2:
                return
            state[index] = 1
            for dep in dependencies[index]:
                visit(dep)
            state[index] = 2

        try:
            for index in range(len(dependencies)):
                visit(index)
        except ValueError as exc:
            return f"错误：{exc}"
        return None

    @staticmethod
    def _normalize_tools(value: object) -> list[str] | None:
        """容忍模型把 tools 写成字符串或字符串数组。"""
        if value is None:
            return None
        if isinstance(value, str):
            return [value] if value.strip() else None
        if isinstance(value, (list, tuple)):
            names = [str(item).strip() for item in value if str(item).strip()]
            return names or None
        return None

    def _resolve(self, role: str) -> SubagentSpec | None:
        return get_subagent_spec(role, self._catalog)

    def _unknown_role(self, role: str) -> str:
        return (
            f"错误：未知子 Agent 角色 {role!r}。可用角色："
            + ", ".join(sorted(self._catalog))
        )

    # ---- 生命周期 ----
    def should_force(self) -> bool:
        """复杂任务还没 delegation 时返回 True，供 Agent 拦截直接 finish。"""
        return self._require_delegation and not self._used

    def attach(self, agent: object) -> None:
        """把 delegation 的中止传播挂到父 Agent 上。"""
        controller = getattr(agent, "controller", None)
        should_abort = getattr(controller, "should_abort", None)
        if callable(should_abort):
            self._should_abort = should_abort
            self._runner.set_should_abort(should_abort)
        register = getattr(agent, "register_abort_callback", None)
        if callable(register):
            register(self.abort)

    def abort(self) -> None:
        self._runner.abort()

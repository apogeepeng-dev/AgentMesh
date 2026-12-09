"""工具执行生命周期（ToolProcessor，对应 PROJECT_PLAN §9.2）。

从 Agent 主循环里抽出的工具执行器，贯穿完整生命周期：
发 tool_call 事件 → on_before → 执行（可选超时）→ on_after / on_error → 发 tool_result 事件。
事件即追踪：每次调用都留下 tool_call/tool_result 两条事件（含耗时/结果）。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.tool.base import ToolCall, ToolResult
from app.runtime.tool.registry import ToolManager

OnBefore = Callable[[ToolCall], Awaitable[None]]
OnAfter = Callable[[ToolCall, ToolResult], Awaitable[None]]
#: 审批门：收到完整 ToolCall（含参数，供审计），返回 True 表示"批准执行"
ApprovalGate = Callable[[ToolCall], Awaitable[bool]]


class ToolProcessor:
    """执行一批工具调用，把生命周期 hook 与事件追踪串起来。"""

    def __init__(
        self,
        tool_manager: ToolManager,
        event_stream: EventStreamProcessor,
        timeout_seconds: float | None = None,
        on_before: OnBefore | None = None,
        on_after: OnAfter | None = None,
        on_error: OnAfter | None = None,
        approval_gate: ApprovalGate | None = None,
        should_abort: Callable[[], bool] | None = None,
    ) -> None:
        self.tool_manager = tool_manager
        self.event_stream = event_stream
        self.timeout_seconds = timeout_seconds
        self.on_before = on_before
        self.on_after = on_after
        self.on_error = on_error
        # 高危工具审批门：返回 True 表示"已批准可执行"（未配置则默认拒绝高危工具）
        self.approval_gate = approval_gate
        # 中止检查：一批工具调用里，用户点"停止"后不应继续执行剩下的副作用操作
        self.should_abort = should_abort

    async def process_tool_calls(self, tool_calls: list[ToolCall]) -> list[ToolResult]:
        results: list[ToolResult] = []
        for call in tool_calls:
            # 中止检查在**每个工具之前**：已批准但未执行的工具要能被打断，
            # 否则"停止"对一批 tool_calls 只会在整批跑完后才生效。
            if self.should_abort is not None and self.should_abort():
                break
            self.event_stream.create_event(
                EventType.TOOL_CALL,
                {"id": call.id, "name": call.name, "arguments": call.arguments},
            )
            if self.on_before is not None:
                await self.on_before(call)
            result = await self._execute(call)
            if result.error is not None and self.on_error is not None:
                await self.on_error(call, result)
            elif self.on_after is not None:
                await self.on_after(call, result)
            self.event_stream.create_event(
                EventType.TOOL_RESULT, self._result_data(result)
            )
            results.append(result)
        return results

    async def _execute(self, call: ToolCall) -> ToolResult:
        if self.tool_manager.requires_approval(call.name):
            allowed = await self.approval_gate(call) if self.approval_gate else False
            if not allowed:
                # 错误信息回喂给模型：让它知道"被拦下了"，从而换个做法或向用户解释，
                # 而不是以为工具坏了、反复重试同一个高危调用
                return ToolResult(
                    tool_call_id=call.id,
                    name=call.name,
                    error=(
                        "高危工具需要人工审批，但未获批准（被拒绝 / 超时 / 未配置审批），"
                        "已跳过执行。请改用其他方式，或向用户说明需要其批准。"
                    ),
                )
        if self.timeout_seconds is None:
            return await self.tool_manager.execute(call)
        try:
            return await asyncio.wait_for(
                self.tool_manager.execute(call), timeout=self.timeout_seconds
            )
        except TimeoutError:
            return ToolResult(
                tool_call_id=call.id,
                name=call.name,
                error=f"Tool '{call.name}' timed out after {self.timeout_seconds}s",
            )

    @staticmethod
    def _result_data(result: ToolResult) -> dict[str, Any]:
        return {
            "tool_call_id": result.tool_call_id,
            "name": result.name,
            "result": result.result,
            "error": result.error,
            # Trace 用它做“工具耗时/成功状态”卡片；原来这两个字段被丢掉了
            "ok": result.error is None,
            "execution_time_ms": result.execution_time_ms,
        }

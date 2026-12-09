"""审批门：把「高危工具需要人工审批」变成**真的挂起-恢复**。

职责边界：
- ``ApprovalService`` 只负责"请求 / 决策 / 等待"；
- ``ToolProcessor`` 只负责"执行前问一句能不能执行"；
- 本模块把两者接起来，并处理三件只有它知道的事：
  1. 事件流里留痕（``approval_required`` / ``approval_decided``，durable 可回放）；
  2. 把执行状态切到 ``APPROVAL_PENDING``（前端据此显示"等待审批"）；
  3. 把**任务中止信号**传给等待逻辑——否则用户在等待审批时点"停止"会挂住。

为什么不用"先失败、让用户重跑"的弱实现：那会丢掉上下文（模型要重新推理一遍），
而且模型看到的只是一句"需要审批"，无法在批准后继续同一次工具调用。
"""

from __future__ import annotations

import json
from typing import Any

from app.auth.approvals import ApprovalRequest, ApprovalService, ApprovalStatus
from app.runtime.core.execution_controller import AgentStatus, ExecutionController
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.tool.base import ToolCall

#: 审计里保留的参数摘要长度上限。参数可能很长（如写入整篇文档），
#: 事件流与审批列表都不该被它撑爆。
MAX_ARGUMENTS_PREVIEW = 500
'''
 ApprovalService 是"审批的引擎"，负责挂起、唤醒、收敛、审计记录；ApprovalGate
 是"审批的接线员"，负责在正确的时机调用引擎，并把引擎不知道的运行时副作用（事件流、
 状态机、中止信号）补上。上一轮解决的是"怎么让协程安全地停和醒"，这一轮解决的是"在 
 Agent 执行流的哪个位置停、停了之后周边世界怎么同步"
'''

def summarize_arguments(arguments: dict[str, Any] | None) -> dict[str, Any]:
    """把参数转成可审计的摘要：能 JSON 化就 JSON 化，超长则截断。"""
    if not arguments:
        return {}
    try:
        rendered = json.dumps(arguments, ensure_ascii=False, default=str)
    except (TypeError, ValueError):  # pragma: no cover - 极端对象
        rendered = str(arguments)
    if len(rendered) <= MAX_ARGUMENTS_PREVIEW:
        return {"summary": rendered}
    return {"summary": rendered[:MAX_ARGUMENTS_PREVIEW] + "…（已截断）"}


class ApprovalGate:
    """``ToolProcessor.approval_gate`` 的实现：问人，然后等人。"""

    def __init__(
        self,
        approvals: ApprovalService,
        event_stream: EventStreamProcessor,
        controller: ExecutionController,
        *,
        task_id: str | None = None,
        timeout_seconds: float | None = None,
        risk: str = "high",
    ) -> None:
        self._approvals = approvals
        self._event_stream = event_stream
        self._controller = controller
        self._task_id = task_id
        self._timeout = timeout_seconds
        self._risk = risk

    async def __call__(self, call: ToolCall) -> bool:
        """返回 True 表示"批准执行"，False 表示跳过该工具。"""
        request = await self._approvals.request(
            call.name,
            self._task_id,
            arguments=summarize_arguments(call.arguments),
            risk=self._risk,
        )
        self._controller.request_approval()  # 切到 APPROVAL_PENDING，前端据此显示"等待审批"
        self._event_stream.create_event(
            EventType.SYSTEM,  # 创建事件类型（系统事件）
            {
                "event": "approval_required",
                "approval_id": request.id,
                "tool_name": call.name,
                "task_id": self._task_id,
                "arguments": request.arguments,
                "timeout_seconds": self._timeout,
            },
        )

        decided = await self._approvals.wait_for_decision(  # 挂起等待，Agent 协程真正停在原地
            request.id,
            timeout=self._timeout,
            abort_event=self._controller.abort_event,
        )
        self._restore_executing()
        self._emit_decision(call, decided)
        return decided.status is ApprovalStatus.APPROVED

    # ---- 私有 ----
    def _restore_executing(self) -> None:
        """无论批准还是拒绝，都要从 APPROVAL_PENDING 回到 EXECUTING。

        "拒绝"只影响这一个工具（模型会收到工具错误并继续），
        **不该**顺带把整个任务判成 aborted——那是 ``reject()`` 的语义，
        在这里用会让一次拒绝变成任务失败。任务真被中止时状态是 ABORTED，
        此时 ``approve()`` 不会生效（守卫在 ExecutionController 里）。
        """
        if self._controller.status is AgentStatus.APPROVAL_PENDING:
            self._controller.approve()

    def _emit_decision(self, call: ToolCall, decided: ApprovalRequest) -> None:
        self._event_stream.create_event(
            EventType.SYSTEM,
            {
                "event": "approval_decided",
                "approval_id": decided.id,
                "tool_name": call.name,
                "status": decided.status.value,
                "decided_by": decided.decided_by,
                "note": decided.note,
                "decision_latency_ms": (
                    round((decided.decided_at - decided.created_at) * 1000, 3)
                    if decided.decided_at is not None
                    else None
                ),
            },
        )

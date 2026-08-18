"""高危审批单测：审批生命周期 + ToolProcessor 审批门。"""

from __future__ import annotations

from typing import Any

from app.auth.approvals import ApprovalService, ApprovalStatus, InMemoryApprovalStore
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.tool.base import Tool, ToolCall
from app.runtime.tool.processor import ToolProcessor
from app.runtime.tool.registry import ToolManager


async def test_approval_lifecycle() -> None:
    service = ApprovalService(InMemoryApprovalStore())

    req = await service.request("delete_files")
    assert req.status is ApprovalStatus.PENDING
    assert await service.is_approved("delete_files") is False

    await service.approve(req.id)
    assert await service.is_approved("delete_files") is True


async def test_approval_gate_blocks_until_approved() -> None:
    service = ApprovalService(InMemoryApprovalStore())
    calls: list[Any] = []

    async def delete_files(**kwargs: Any) -> Any:
        calls.append(kwargs)
        return "deleted"

    manager = ToolManager(
        [
            Tool(
                name="delete_files",
                description="",
                parameters={},
                function=delete_files,
                requires_approval=True,
            )
        ]
    )
    processor = ToolProcessor(
        manager,
        EventStreamProcessor(),
        approval_gate=lambda name: service.is_approved(name),
    )

    # 未批准 → 阻止，函数不执行
    result = await processor.process_tool_calls([ToolCall(name="delete_files", arguments={})])
    assert result[0].error == "需要人工审批"
    assert calls == []

    # 发起审批并批准
    req = await service.request("delete_files")
    await service.approve(req.id)

    # 已批准 → 执行
    result = await processor.process_tool_calls([ToolCall(name="delete_files", arguments={})])
    assert result[0].error is None
    assert calls == [{}]

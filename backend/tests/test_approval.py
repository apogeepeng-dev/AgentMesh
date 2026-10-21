"""高危审批单测：审批生命周期 + 等待决策 + ToolProcessor 审批门。

端到端"挂起-恢复"见 ``test_hitl.py``。
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.auth.approvals import (
    ApprovalService,
    ApprovalStatus,
    InMemoryApprovalStore,
)
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.tool.base import Tool, ToolCall
from app.runtime.tool.processor import ToolProcessor
from app.runtime.tool.registry import ToolManager


def _service() -> ApprovalService:
    return ApprovalService(InMemoryApprovalStore())


async def test_approval_lifecycle() -> None:
    service = _service()

    req = await service.request("delete_files", arguments={"path": "/tmp/x"})
    assert req.status is ApprovalStatus.PENDING
    assert req.task_id is None
    assert req.arguments == {"path": "/tmp/x"}
    assert await service.is_approved("delete_files") is False

    await service.approve(req.id, decided_by="alice")
    assert await service.is_approved("delete_files") is True
    assert req.decided_by == "alice"
    assert req.decided_at is not None


async def test_decision_is_final_and_not_overwritable() -> None:
    """已决的审批不能被改判：审计记录必须保持"第一次决定"。"""
    service = _service()
    req = await service.request("delete_files")

    await service.deny(req.id, decided_by="bob", note="不允许")
    again = await service.approve(req.id, decided_by="alice")

    assert again.status is ApprovalStatus.DENIED
    assert again.decided_by == "bob"
    assert again.note == "不允许"


async def test_list_filters_by_status_and_sorts() -> None:
    service = _service()
    first = await service.request("a")
    second = await service.request("b")
    await service.approve(second.id)

    pending = await service.list_pending()
    assert [r.id for r in pending] == [first.id]
    assert len(await service.list_all(ApprovalStatus.APPROVED)) == 1
    assert len(await service.list_all()) == 2


# ---------------- 等待决策 ----------------


async def test_wait_returns_when_approved_concurrently() -> None:
    service = _service()
    req = await service.request("write_file")

    async def approve_soon() -> None:
        await asyncio.sleep(0.01)
        await service.approve(req.id, decided_by="alice")

    approver = asyncio.create_task(approve_soon())
    decided = await service.wait_for_decision(req.id, timeout=2.0)
    await approver

    assert decided.status is ApprovalStatus.APPROVED
    assert decided.decided_by == "alice"


async def test_wait_times_out_and_treats_as_denied() -> None:
    """没人审批时必须收敛（fail-safe），否则任务永久挂住。"""
    service = _service()
    req = await service.request("write_file")

    decided = await service.wait_for_decision(req.id, timeout=0.05)

    assert decided.status is ApprovalStatus.EXPIRED
    assert decided.decided_by == "system"
    assert "按拒绝处理" in (decided.note or "")


async def test_wait_aborts_when_task_aborted() -> None:
    """等待审批期间用户点"停止"必须能立刻收敛。"""
    service = _service()
    req = await service.request("write_file")
    abort_event = asyncio.Event()

    async def abort_soon() -> None:
        await asyncio.sleep(0.01)
        abort_event.set()

    aborter = asyncio.create_task(abort_soon())
    decided = await service.wait_for_decision(
        req.id, timeout=10.0, abort_event=abort_event
    )
    await aborter

    assert decided.status is ApprovalStatus.EXPIRED
    assert "中止" in (decided.note or "")


async def test_wait_returns_immediately_if_already_decided() -> None:
    service = _service()
    req = await service.request("write_file")
    await service.approve(req.id)

    decided = await service.wait_for_decision(req.id, timeout=0.001)

    assert decided.status is ApprovalStatus.APPROVED


async def test_wait_unknown_approval_raises() -> None:
    service = _service()
    with pytest.raises(KeyError):
        await service.wait_for_decision("nope")


# ---------------- 审批门 ----------------


async def test_approval_gate_blocks_until_approved() -> None:
    service = _service()
    calls: list[dict[str, Any]] = []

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
        # 门收到完整 ToolCall（含参数，供审计）
        approval_gate=lambda call: service.is_approved(call.name),
    )

    # 未批准 → 阻止，函数不执行
    result = await processor.process_tool_calls([ToolCall(name="delete_files", arguments={})])
    assert result[0].error is not None
    assert "未获批准" in result[0].error
    assert calls == []

    # 发起审批并批准
    req = await service.request("delete_files")
    await service.approve(req.id)

    # 已批准 → 执行
    result = await processor.process_tool_calls([ToolCall(name="delete_files", arguments={})])
    assert result[0].error is None
    assert calls == [{}]


async def test_gate_receives_arguments_for_audit() -> None:
    """审批门必须拿到参数：否则人根本不知道自己批的是什么。"""
    seen: list[ToolCall] = []

    async def writer(**kwargs: Any) -> str:
        return "ok"

    manager = ToolManager(
        [
            Tool(
                name="write_file",
                description="",
                parameters={},
                function=writer,
                requires_approval=True,
            )
        ]
    )

    async def gate(call: ToolCall) -> bool:
        seen.append(call)
        return True

    processor = ToolProcessor(manager, EventStreamProcessor(), approval_gate=gate)
    await processor.process_tool_calls(
        [ToolCall(name="write_file", arguments={"path": "a.txt", "content": "hi"})]
    )

    assert len(seen) == 1
    assert seen[0].arguments["path"] == "a.txt"


async def test_safe_tool_never_asks_gate() -> None:
    asked: list[str] = []

    async def safe(**kwargs: Any) -> str:
        return "ok"

    async def gate(call: ToolCall) -> bool:  # pragma: no cover - 不应被调用
        asked.append(call.name)
        return False

    manager = ToolManager(
        [Tool(name="safe", description="", parameters={}, function=safe)]
    )
    processor = ToolProcessor(manager, EventStreamProcessor(), approval_gate=gate)

    result = await processor.process_tool_calls([ToolCall(name="safe", arguments={})])

    assert result[0].error is None
    assert asked == []

"""审批路由：列出 / 批准 / 拒绝（对应 PROJECT_PLAN §17）。

批准/拒绝会**唤醒挂起中的 Agent 协程**（见 ``ApprovalService.wait_for_decision``），
因此它不是"改一个状态字段"，而是真的让任务继续往下走。

``GET /api/approvals?status=`` 不带参数时只列待审批；带 ``status=all`` 可查历史
（审计用：谁在什么时候批了什么）。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.approvals import ApprovalRequest, ApprovalService, ApprovalStatus
from app.auth.deps import get_approval_service

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("", response_model=list[ApprovalRequest])
async def list_approvals(
    service: Annotated[ApprovalService, Depends(get_approval_service)],
    status: Annotated[
        str | None, Query(description="pending / approved / denied / expired / all")
    ] = None,
) -> list[ApprovalRequest]:
    """默认列出待审批；``status=all`` 查全部历史（审计）。"""
    if status is None or status == "pending":
        return await service.list_pending()
    if status == "all":
        return await service.list_all()
    try:
        wanted = ApprovalStatus(status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"未知状态: {status}") from exc
    return await service.list_all(wanted)


@router.post("/{approval_id}/approve", response_model=ApprovalRequest)
async def approve(
    approval_id: str,
    service: Annotated[ApprovalService, Depends(get_approval_service)],
    decided_by: str = Query(default="admin", description="决策人（接 RBAC 后取当前用户）"),
) -> ApprovalRequest:
    """批准某审批，并唤醒等待中的 Agent。"""
    try:
        return await service.approve(approval_id, decided_by=decided_by)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{approval_id}/deny", response_model=ApprovalRequest)
async def deny(
    approval_id: str,
    service: Annotated[ApprovalService, Depends(get_approval_service)],
    decided_by: str = Query(default="admin", description="决策人"),
    note: str | None = Query(default=None, description="拒绝原因（审计）"),
) -> ApprovalRequest:
    """拒绝某审批：被拦下的工具不会执行，模型会收到工具错误并改道。"""
    try:
        return await service.deny(approval_id, decided_by=decided_by, note=note)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

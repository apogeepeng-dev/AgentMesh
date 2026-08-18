"""审批路由：列出待审批 / 批准 / 拒绝。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.auth.approvals import ApprovalRequest, ApprovalService
from app.auth.deps import get_approval_service

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("", response_model=list[ApprovalRequest])
async def list_pending(
    service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> list[ApprovalRequest]:
    """列出待审批请求。"""
    return await service.list_pending()


@router.post("/{approval_id}/approve", response_model=ApprovalRequest)
async def approve(
    approval_id: str,
    service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> ApprovalRequest:
    """批准某审批。"""
    try:
        return await service.approve(approval_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{approval_id}/deny", response_model=ApprovalRequest)
async def deny(
    approval_id: str,
    service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> ApprovalRequest:
    """拒绝某审批。"""
    try:
        return await service.deny(approval_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

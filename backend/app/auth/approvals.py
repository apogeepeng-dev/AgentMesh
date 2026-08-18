"""高危操作审批（HITL，对应 PROJECT_PLAN §15）。"""

from __future__ import annotations

import time
import uuid
from abc import ABC, abstractmethod
from enum import StrEnum

from pydantic import BaseModel, Field


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"


class ApprovalRequest(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    tool_name: str
    task_id: str | None = None
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: float = Field(default_factory=time.time)


class ApprovalStore(ABC):
    """审批存储抽象。"""

    @abstractmethod
    async def create(self, request: ApprovalRequest) -> ApprovalRequest:
        """创建审批请求。"""

    @abstractmethod
    async def get(self, approval_id: str) -> ApprovalRequest | None:
        """按 id 查审批。"""

    @abstractmethod
    async def list(self, status: ApprovalStatus | None = None) -> list[ApprovalRequest]:
        """列出审批，可按状态过滤。"""


class InMemoryApprovalStore(ApprovalStore):
    def __init__(self) -> None:
        self._requests: dict[str, ApprovalRequest] = {}

    async def create(self, request: ApprovalRequest) -> ApprovalRequest:
        self._requests[request.id] = request
        return request

    async def get(self, approval_id: str) -> ApprovalRequest | None:
        return self._requests.get(approval_id)

    async def list(self, status: ApprovalStatus | None = None) -> list[ApprovalRequest]:
        requests = list(self._requests.values())
        if status is not None:
            requests = [r for r in requests if r.status == status]
        return requests


class ApprovalService:
    """审批请求的创建 / 批准 / 拒绝 / 查询。"""

    def __init__(self, store: ApprovalStore) -> None:
        self._store = store

    async def request(self, tool_name: str, task_id: str | None = None) -> ApprovalRequest:
        """发起一次审批请求（pending）。"""
        req = ApprovalRequest(tool_name=tool_name, task_id=task_id)
        await self._store.create(req)
        return req

    async def approve(self, approval_id: str) -> ApprovalRequest:
        req = await self._store.get(approval_id)
        if req is None:
            raise KeyError(f"审批不存在: {approval_id}")
        req.status = ApprovalStatus.APPROVED
        return req

    async def deny(self, approval_id: str) -> ApprovalRequest:
        req = await self._store.get(approval_id)
        if req is None:
            raise KeyError(f"审批不存在: {approval_id}")
        req.status = ApprovalStatus.DENIED
        return req

    async def list_pending(self) -> list[ApprovalRequest]:
        return await self._store.list(ApprovalStatus.PENDING)

    async def is_approved(self, tool_name: str) -> bool:
        """某工具是否已有"已批准"的审批。"""
        approved = await self._store.list(ApprovalStatus.APPROVED)
        return any(r.tool_name == tool_name for r in approved)

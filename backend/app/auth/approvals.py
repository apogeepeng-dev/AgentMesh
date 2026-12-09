"""高危操作审批（HITL，对应 PROJECT_PLAN §15 / §5.4 #13-14）。

生产级 HITL 的关键不是"记一条审批"，而是让**运行中的 Agent 真的挂起**、
审批后**从原地继续**。本模块提供三件事：

1. **请求 + 决策**：``request`` / ``approve`` / ``deny``；
2. **可等待的决策**：``wait_for_decision`` —— 让 Agent 协程停在原地，
   而不是"记一笔然后继续执行"（那等于没有拦截）；
3. **三种退出路径**：批准 / 拒绝 / 超时或任务被中止。
   后两者**必须**收敛，否则一个没人点按钮的高危操作会永久挂住任务。

"""

from __future__ import annotations

import asyncio
import time
import uuid
from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

#: 默认等待人工决策的时长。超时按**拒绝**处理（fail-safe）：
#: 没人审批时宁可什么都不做，也不能默认执行高危操作。
DEFAULT_TIMEOUT_SECONDS = 300.0
'''
这个模块实现的是生产级 HITL 的挂起-唤醒闭环：高危工具调用前先创建审批
请求，Agent 协程用 asyncio.Event 真正阻塞在 wait_for_decision 上，而不是
记一笔就继续跑；人工 approve/deny 后唤醒协程从原地恢复。

设计的核心是三路收敛——批准、拒绝、超时或任务中止，任一触发即返回，避免没人点
按钮导致任务永久挂死；超时按拒绝处理，保证 fail-safe。审批记录本身兼任审计日志，
EXPIRED 与 DENIED 分开，且已决请求不可改判。

生产化上它留了清晰的扩展缝：ApprovalStore 抽象掉存储，但 waiter 目前是进程内内存
、决策原子性和落库还需加强，多实例部署时要换成 Redis 或 DB 方案。
'''

class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    #: 超时未决或被中止——与"人工拒绝"区分开，便于审计时看清原因
    EXPIRED = "expired"


class ApprovalRequest(BaseModel):
    """一条审批请求（同时是审计记录）。"""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    tool_name: str
    task_id: str | None = None
    #: 参数摘要（截断后的 JSON），用于让人知道"到底要执行什么"
    arguments: dict[str, Any] = Field(default_factory=dict)
    risk: str = "high"
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: float = Field(default_factory=time.time)
    decided_at: float | None = None
    #: 谁做的决策（MVP 记为调用方声明的身份；接 RBAC 后填真实用户）
    decided_by: str | None = None
    #: 决策原因 / 超时或中止说明
    note: str | None = None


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
    # 要求传入ApprovalRequest类对象
    async def create(self, request: ApprovalRequest) -> ApprovalRequest:
        self._requests[request.id] = request
        return request

    async def get(self, approval_id: str) -> ApprovalRequest | None:
        return self._requests.get(approval_id)

    async def list(self, status: ApprovalStatus | None = None) -> list[ApprovalRequest]:
        requests = list(self._requests.values())
        if status is not None:
            requests = [r for r in requests if r.status == status]
        return sorted(requests, key=lambda r: r.created_at)


class ApprovalService:
    """审批请求的创建 / 决策 / 等待。"""

    def __init__(self, store: ApprovalStore) -> None:
        self._store = store
        # 每个未决审批一个 Event：approve/deny 时唤醒等待中的 Agent 协程
        self._waiters: dict[str, asyncio.Event] = {}

    # ---- 请求与决策 ----
    async def request(
        self,
        tool_name: str,
        task_id: str | None = None,
        *,
        arguments: dict[str, Any] | None = None,
        risk: str = "high",
    ) -> ApprovalRequest:
        """发起一次审批请求（pending）。"""
        req = ApprovalRequest(
            tool_name=tool_name, task_id=task_id, arguments=arguments or {}, risk=risk
        )
        await self._store.create(req)
        return req

    async def approve(
        self, approval_id: str, *, decided_by: str = "admin", note: str | None = None
    ) -> ApprovalRequest:
        return await self._decide(approval_id, ApprovalStatus.APPROVED, decided_by, note)

    async def deny(
        self, approval_id: str, *, decided_by: str = "admin", note: str | None = None
    ) -> ApprovalRequest:
        return await self._decide(approval_id, ApprovalStatus.DENIED, decided_by, note)

    async def _decide(
        self,
        approval_id: str,
        status: ApprovalStatus,
        decided_by: str,
        note: str | None,
    ) -> ApprovalRequest:
        req = await self._store.get(approval_id)
        if req is None:
            raise KeyError(f"审批不存在: {approval_id}")
        # 已决的请求不允许被改判：审计记录必须保持"第一次决定"
        if req.status is not ApprovalStatus.PENDING:
            return req
        req.status = status
        req.decided_at = time.time()
        req.decided_by = decided_by
        req.note = note
        self._notify(approval_id)
        return req

    # ---- 等待决策（挂起 Agent）----
    async def wait_for_decision(
        self,
        approval_id: str,
        *,
        timeout: float | None = DEFAULT_TIMEOUT_SECONDS,
        abort_event: asyncio.Event | None = None,
    ) -> ApprovalRequest:
        """阻塞直到"已决 / 超时 / 被中止"，返回最终审批记录。

        ``abort_event`` 是任务中止信号（``ExecutionController.abort_event``）：
        等待审批期间用户点"停止"也必须能立刻收敛，否则任务会挂在这里。
        """
        req = await self._store.get(approval_id)
        if req is None:
            raise KeyError(f"审批不存在: {approval_id}")
        if req.status is not ApprovalStatus.PENDING:
            return req

        waiter = self._waiter_for(approval_id)
        tasks = [asyncio.create_task(waiter.wait(), name=f"approval-{approval_id}")]
        if abort_event is not None:
            tasks.append(asyncio.create_task(abort_event.wait(), name=f"abort-{approval_id}"))
        try:
            await asyncio.wait(
                tasks, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            for task in tasks:
                task.cancel()
            self._waiters.pop(approval_id, None)

        current = await self._store.get(approval_id)
        if current is None:  # pragma: no cover - 存储被外部清空
            raise KeyError(f"审批不存在: {approval_id}")
        if current.status is not ApprovalStatus.PENDING:
            return current

        # 仍 pending：只可能是超时或任务被中止，两种都按"未获批准"收敛
        aborted = abort_event is not None and abort_event.is_set()
        current.status = ApprovalStatus.EXPIRED
        current.decided_at = time.time()
        current.decided_by = "system"
        current.note = "任务被中止" if aborted else f"等待超过 {timeout}s，按拒绝处理"
        return current

    async def request_and_wait(
        self,
        tool_name: str,
        task_id: str | None = None,
        *,
        arguments: dict[str, Any] | None = None,
        timeout: float | None = DEFAULT_TIMEOUT_SECONDS,
        abort_event: asyncio.Event | None = None,
    ) -> ApprovalRequest:
        """一步完成：建请求 → 挂起等待 → 返回最终记录。"""
        req = await self.request(tool_name, task_id, arguments=arguments)
        return await self.wait_for_decision(
            req.id, timeout=timeout, abort_event=abort_event
        )

    # ---- 查询 ----
    async def list_pending(self) -> list[ApprovalRequest]:
        return await self._store.list(ApprovalStatus.PENDING)

    async def list_all(self, status: ApprovalStatus | None = None) -> list[ApprovalRequest]:
        """列表（审计用；``status=None`` 返回全部历史）。"""
        return await self._store.list(status)

    async def is_approved(self, tool_name: str) -> bool:
        """某工具是否已有"已批准"的审批。

        注意这是**按工具名**判断的粗粒度接口（保留给老的调用方）；
        需要"这一次调用是否被批准"请用 :meth:`wait_for_decision` 返回的记录。
        """
        approved = await self._store.list(ApprovalStatus.APPROVED)
        return any(r.tool_name == tool_name for r in approved)

    # ---- 私有 ----
    def _waiter_for(self, approval_id: str) -> asyncio.Event:
        event = self._waiters.get(approval_id)
        if event is None:
            event = asyncio.Event()
            self._waiters[approval_id] = event
        return event

    def _notify(self, approval_id: str) -> None:
        event = self._waiters.get(approval_id)
        if event is not None:
            event.set()

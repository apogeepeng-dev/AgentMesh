"""数据实体（对应 §16 的 PostgreSQL 表，Phase 3 先落内存版）。

实体与 Runtime 内核解耦：Task/Session 属于 server 层（§8.2 澄清），
不反向依赖 runtime/。
"""

from __future__ import annotations

import time
import uuid
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class TaskStatus(StrEnum):
    """任务状态机（与 Runtime 的 AgentStatus 对应，但独立于 Runtime 内核）。"""

    PENDING = "pending"
    RUNNING = "running"
    FINISHED = "finished"
    ABORTED = "aborted"
    ERROR = "error"


class Task(BaseModel):
    """一次任务：一个 goal + 指定模型，驱动一次 Agent 运行。"""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    goal: str
    session_id: str | None = None
    model_id: str = "deepseek-chat"
    status: TaskStatus = TaskStatus.PENDING
    created_at: float = Field(default_factory=time.time)


class Session(BaseModel):
    """会话：任务的轻量分组（标题）。"""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    title: str = "新会话"
    created_at: float = Field(default_factory=time.time)


class StoredEvent(BaseModel):
    """持久化的事件（从 Runtime BaseEvent 派生，带 per-task 单调 seq）。

    seq 由 EventStore 分配，供 SSE 断线重连的 ``events?after=`` 回放。
    """

    id: str
    task_id: str
    type: str
    data: dict[str, Any] = Field(default_factory=dict)
    seq: int = 0
    timestamp: float = Field(default_factory=time.time)

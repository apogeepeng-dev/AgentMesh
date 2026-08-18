"""API 请求/响应 schema（Pydantic）。"""

from __future__ import annotations

from pydantic import BaseModel


class TaskCreate(BaseModel):
    """创建任务的请求体。"""

    goal: str
    model_id: str = "deepseek-chat"
    session_id: str | None = None


class SessionCreate(BaseModel):
    """创建会话的请求体。"""

    title: str = "新会话"

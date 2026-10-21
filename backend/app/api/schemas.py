"""API 请求/响应 schema（Pydantic） 定义出入参
"""

from __future__ import annotations

from pydantic import BaseModel

from app.auth.users import UserRole


class TaskCreate(BaseModel):
    """创建任务的请求体。"""

    goal: str
    model_id: str = "deepseek-chat"
    session_id: str | None = None


class SessionCreate(BaseModel):
    """创建会话的请求体。"""

    title: str = "新会话"


class RegisterRequest(BaseModel):
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str


class UserPublic(BaseModel):
    """对外暴露的用户（不含密码哈希）。"""

    id: str
    email: str
    role: UserRole
    created_at: float

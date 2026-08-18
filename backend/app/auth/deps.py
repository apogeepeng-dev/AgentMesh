"""认证依赖注入：get_current_user / require_role（对应 PROJECT_PLAN §15 RBAC）。"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import PyJWTError

from app.auth.approvals import ApprovalService, ApprovalStore, InMemoryApprovalStore
from app.auth.service import AuthService
from app.auth.users import InMemoryUserStore, User, UserRole, UserStore
from app.core.config import get_settings

_bearer = HTTPBearer(auto_error=False)


@lru_cache
def get_user_store() -> UserStore:
    return InMemoryUserStore()


@lru_cache
def get_auth_service() -> AuthService:
    return AuthService(get_user_store(), secret_key=get_settings().secret_key)


@lru_cache
def get_approval_store() -> ApprovalStore:
    return InMemoryApprovalStore()


@lru_cache
def get_approval_service() -> ApprovalService:
    return ApprovalService(get_approval_store())


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    """从 Authorization: Bearer 头解析并加载当前用户。"""
    if credentials is None:
        raise HTTPException(status_code=401, detail="未认证")
    try:
        payload = auth_service.decode(credentials.credentials)
    except PyJWTError:
        raise HTTPException(status_code=401, detail="token 无效") from None
    user = await auth_service.get_user(payload.get("sub", ""))
    if user is None:
        raise HTTPException(status_code=401, detail="用户不存在")
    return user


def require_role(role: UserRole) -> Any:
    """构造"要求指定角色"的依赖（角色不符返回 403）。"""

    async def dependency(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role != role:
            raise HTTPException(status_code=403, detail="权限不足")
        return user

    return dependency

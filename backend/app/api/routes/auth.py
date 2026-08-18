"""认证路由：注册 / 登录 / 当前用户 / 管理员。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.schemas import LoginRequest, RegisterRequest, TokenResponse, UserPublic
from app.auth.deps import get_auth_service, get_current_user, require_role
from app.auth.service import AuthService
from app.auth.users import User, UserRole

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(
    payload: RegisterRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    """注册并直接返回 token。"""
    try:
        user = await auth_service.register(payload.email, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    access, refresh = auth_service.issue_tokens(user.id)
    return TokenResponse(access_token=access, refresh_token=refresh)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    """登录，成功返回 token。"""
    tokens = await auth_service.login(payload.email, payload.password)
    if tokens is None:
        raise HTTPException(status_code=401, detail="邮箱或密码错误")
    return TokenResponse(access_token=tokens[0], refresh_token=tokens[1])


@router.get("/me", response_model=UserPublic)
async def me(user: Annotated[User, Depends(get_current_user)]) -> UserPublic:
    """返回当前用户（不含密码哈希）。"""
    return UserPublic(
        id=user.id, email=user.email, role=user.role, created_at=user.created_at
    )


@router.get("/admin")
async def admin(
    user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
) -> dict[str, str]:
    """管理员专属端点（RBAC 演示）。"""
    return {"message": f"admin only: {user.email}"}

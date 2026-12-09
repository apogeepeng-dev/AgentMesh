"""认证服务（注册/登录/鉴权，对应 PROJECT_PLAN §15）。
它是认证体系里"业务逻辑"和"安全原语"之间的那一层——上层 HTTP 接口
（注册/登录/刷新端点）只调它，不直接碰 bcrypt 或 PyJWT
"""

from __future__ import annotations

from typing import Any

from app.auth.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.auth.users import User, UserStore


class AuthService:
    """注册 + 登录 + 签发/校验 JWT。"""

    def __init__(
        self,
        user_store: UserStore,
        secret_key: str,
        access_minutes: int = 30,
        refresh_days: int = 7,
    ) -> None:
        self._store = user_store
        self._secret = secret_key
        self._access_minutes = access_minutes
        self._refresh_days = refresh_days

    async def register(self, email: str, password: str) -> User:
        """注册新用户；邮箱已存在抛 ValueError。"""
        if await self._store.get_by_email(email) is not None:
            raise ValueError("邮箱已注册")
        user = User(email=email, hashed_password=hash_password(password))
        await self._store.create(user)
        return user

    async def login(self, email: str, password: str) -> tuple[str, str] | None:
        """校验凭据，成功返回 (access_token, refresh_token)，失败返回 None。"""
        user = await self._store.get_by_email(email)
        if user is None or not verify_password(password, user.hashed_password):
            return None
        return self.issue_tokens(user.id)

    async def get_user(self, user_id: str) -> User | None:
        """按 id 查用户。"""
        return await self._store.get(user_id)

    def issue_tokens(self, user_id: str) -> tuple[str, str]:
        """为某用户签发 access + refresh token。"""
        return (
            create_access_token(user_id, self._secret, self._access_minutes),
            create_refresh_token(user_id, self._secret, self._refresh_days),
        )

    def decode(self, token: str) -> dict[str, Any]:
        """解码并校验 JWT。"""
        return decode_token(token, self._secret)

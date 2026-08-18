"""认证单测：bcrypt + JWT + 注册/登录。"""

from __future__ import annotations

import pytest

from app.auth.security import (
    create_access_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.auth.service import AuthService
from app.auth.users import InMemoryUserStore, UserRole

_SECRET = "test-secret-key-that-is-long-enough-32bytes"


def test_password_hash_verify() -> None:
    hashed = hash_password("secret")
    assert verify_password("secret", hashed)
    assert not verify_password("wrong", hashed)


def test_jwt_roundtrip() -> None:
    token = create_access_token("user-1", _SECRET)
    payload = decode_token(token, _SECRET)
    assert payload["sub"] == "user-1"
    assert payload["type"] == "access"


async def test_register_and_login() -> None:
    service = AuthService(InMemoryUserStore(), secret_key=_SECRET)

    user = await service.register("a@b.com", "password123")
    assert user.role is UserRole.USER

    tokens = await service.login("a@b.com", "password123")
    assert tokens is not None
    access, _refresh = tokens
    assert decode_token(access, _SECRET)["sub"] == user.id

    assert await service.login("a@b.com", "wrong") is None


async def test_register_duplicate_email_raises() -> None:
    service = AuthService(InMemoryUserStore(), secret_key=_SECRET)
    await service.register("a@b.com", "password123")

    with pytest.raises(ValueError, match="已注册"):
        await service.register("a@b.com", "another")

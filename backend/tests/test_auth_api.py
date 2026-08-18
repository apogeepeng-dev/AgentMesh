"""认证 API 集成测试：注册/登录/RBAC（未认证 401，非 admin 403）。"""

from __future__ import annotations

import httpx
import pytest

from app.auth.deps import get_auth_service, get_user_store
from app.auth.security import hash_password
from app.auth.service import AuthService
from app.auth.users import InMemoryUserStore, User, UserRole
from app.main import app

_SECRET = "test-secret-key-that-is-long-enough-32bytes"


@pytest.fixture
async def api_client():
    store = InMemoryUserStore()
    service = AuthService(store, secret_key=_SECRET)
    app.dependency_overrides[get_auth_service] = lambda: service
    app.dependency_overrides[get_user_store] = lambda: store
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c, store
    app.dependency_overrides.clear()


async def test_register_login_and_me(api_client) -> None:
    client, _store = api_client

    # 未认证访问 /me → 401
    resp = await client.get("/api/auth/me")
    assert resp.status_code == 401

    # 注册 → 201 + token
    resp = await client.post(
        "/api/auth/register", json={"email": "a@b.com", "password": "pw123456"}
    )
    assert resp.status_code == 201
    access = resp.json()["access_token"]

    # 用 token 访问 /me → 200，且不暴露密码哈希
    resp = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert resp.status_code == 200
    assert resp.json()["email"] == "a@b.com"
    assert "hashed_password" not in resp.json()

    # 密码错误 → 401
    resp = await client.post(
        "/api/auth/login", json={"email": "a@b.com", "password": "wrong"}
    )
    assert resp.status_code == 401


async def test_rbac_admin_only(api_client) -> None:
    client, store = api_client

    # 普通用户 → 403
    resp = await client.post(
        "/api/auth/register", json={"email": "u@b.com", "password": "pw123456"}
    )
    user_token = resp.json()["access_token"]
    resp = await client.get("/api/auth/admin", headers={"Authorization": f"Bearer {user_token}"})
    assert resp.status_code == 403

    # 管理员 → 200
    admin = User(
        email="admin@b.com", hashed_password=hash_password("pw123456"), role=UserRole.ADMIN
    )
    await store.create(admin)
    resp = await client.post(
        "/api/auth/login", json={"email": "admin@b.com", "password": "pw123456"}
    )
    admin_token = resp.json()["access_token"]
    resp = await client.get("/api/auth/admin", headers={"Authorization": f"Bearer {admin_token}"})
    assert resp.status_code == 200

"""认证安全原语（JWT + bcrypt，对应 PROJECT_PLAN §15）。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt


def hash_password(password: str) -> str:
    """bcrypt 哈希密码。"""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    """校验密码是否匹配哈希。"""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(subject: str, secret: str, expires_minutes: int = 30) -> str:
    """签发 access token。"""
    payload: dict[str, Any] = {
        "sub": subject,
        "type": "access",
        "exp": datetime.now(UTC) + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def create_refresh_token(subject: str, secret: str, expires_days: int = 7) -> str:
    """签发 refresh token。"""
    payload: dict[str, Any] = {
        "sub": subject,
        "type": "refresh",
        "exp": datetime.now(UTC) + timedelta(days=expires_days),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_token(token: str, secret: str) -> dict[str, Any]:
    """解码并校验 JWT，返回 payload。"""
    return jwt.decode(token, secret, algorithms=["HS256"])

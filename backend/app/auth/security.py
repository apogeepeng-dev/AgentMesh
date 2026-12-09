"""
认证安全原语（JWT + bcrypt，对应 PROJECT_PLAN §15）。

认证安全原语层，提供四类最基础的能力，供上层（登录接口、鉴权中间件）调用
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

'''
bcrypt（密码哈希）
核心思想是"慢即是安全"
'''
def hash_password(password: str) -> str:
    """bcrypt 哈希密码。"""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    """校验密码是否匹配哈希。"""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False

'''
JWT（JSON Web Token）
一个 JWT 是三段用 . 分隔的 Base64URL 字符串
header.payload.signature
header: {"alg": "HS256", "typ": "JWT"} 声明用什么算法签名
payload: {"sub": "user_id", "type": "access", "exp": 1690000000} 存放"声明"，即业务数据
signature: HMAC-SHA256(header + "." + payload, secret)
           把前两段拼起来，用只有服务端知道的密钥 secret 做 HMAC-SHA256，结果附在第三段
'''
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

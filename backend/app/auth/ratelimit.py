"""限流（令牌桶，对应 PROJECT_PLAN §15）。

MVP 内存实现，按 key（user_id/api_key/IP）分桶；Redis 后置（Phase 12）。
"""

from __future__ import annotations

import time

from fastapi import HTTPException


class TokenBucket:
    """内存令牌桶：容量 + 匀速补充，按 key 分桶。"""
# 按 key 维护"令牌桶"，决定某次请求能不能拿到令牌
    def __init__(self, capacity: int, refill_per_second: float) -> None:
        self.capacity = capacity
        self.refill_per_second = refill_per_second
        self._tokens: dict[str, float] = {}
        self._last: dict[str, float] = {}

    def allow(self, key: str) -> bool:
        """尝试取一个令牌；成功返回 True，桶空返回 False。"""
        now = time.monotonic()
        last = self._last.get(key, now)
        current = self._tokens.get(key, float(self.capacity))
        current = min(self.capacity, current + (now - last) * self.refill_per_second)
        self._last[key] = now
        if current >= 1.0:
            self._tokens[key] = current - 1.0
            return True
        self._tokens[key] = current
        return False


class RateLimiter:
    """限流器：超限抛 429。"""
# 调用桶，拿不到令牌就抛 HTTPException(429, "请求过于频繁")
    def __init__(self, bucket: TokenBucket) -> None:
        self._bucket = bucket

    def check(self, key: str) -> None:
        if not self._bucket.allow(key):
            raise HTTPException(status_code=429, detail="请求过于频繁")

"""限流单测：令牌桶耗尽 + 429。"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.auth.ratelimit import RateLimiter, TokenBucket


def test_token_bucket_exhausts() -> None:
    bucket = TokenBucket(capacity=2, refill_per_second=0.0)
    assert bucket.allow("k") is True
    assert bucket.allow("k") is True
    assert bucket.allow("k") is False  # 桶空


def test_token_bucket_isolated_by_key() -> None:
    bucket = TokenBucket(capacity=1, refill_per_second=0.0)
    assert bucket.allow("a") is True
    assert bucket.allow("a") is False
    assert bucket.allow("b") is True  # 不同 key 独立


def test_rate_limiter_raises_429() -> None:
    limiter = RateLimiter(TokenBucket(capacity=1, refill_per_second=0.0))
    limiter.check("k")  # 不抛
    with pytest.raises(HTTPException) as exc:
        limiter.check("k")
    assert exc.value.status_code == 429

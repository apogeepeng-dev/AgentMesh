"""错误分类与重试的可运行验证（G 迭代）。

不依赖 mock：用**真实 httpx 客户端**打真实错误码，观察重试是否按分类发生。

三个场景：
1. 连接被拒（端口关闭）→ 可重试：应当尝试 3 次，带指数退避，最后失败；
2. 401（错误 api_key）→ 不可重试：只尝试 1 次；
3. 连续失败触发熔断 → 后续调用一次请求都不发。

运行：``python -m scripts.demo_error_handler``
"""

from __future__ import annotations

import asyncio
import time

from app.runtime.core.error_handler import (
    CircuitBreaker,
    CircuitOpenError,
    ErrorHandler,
    RetryPolicy,
    classify,
)
from app.runtime.model.openai import OpenAICompatibleClient

MESSAGES = [{"role": "user", "content": "hi"}]


async def _one_attempt(client: OpenAICompatibleClient) -> None:
    response = await client.chat(
        {"model": "deepseek-chat", "messages": MESSAGES, "max_tokens": 8}
    )
    _ = response["choices"][0]["message"]["content"]


async def scenario(
    title: str,
    client: OpenAICompatibleClient,
    handler: ErrorHandler,
) -> None:
    started = time.monotonic()
    attempts = 0
    retries: list[tuple[str, int, str]] = []
    handler.on_retry = lambda label, attempt, exc: retries.append(
        (label, attempt, classify(exc).value)
    )

    async def counted() -> None:
        nonlocal attempts
        attempts += 1
        await _one_attempt(client)

    print(f"\n===== {title} =====")
    try:
        await handler.run(counted, label="model")
    except Exception as exc:  # noqa: BLE001 - 演示用
        elapsed = (time.monotonic() - started) * 1000
        print(f"结果: 失败 {type(exc).__name__}: {str(exc)[:80]}")
        print(f"实际请求次数: {attempts}   重试次数: {len(retries)}   总耗时: {elapsed:.0f} ms")
        print(f"分类: {classify(exc).value}")
        print(f"重试记录: {retries}")
    else:
        print("结果: 成功")
    finally:
        await client.close()


async def main() -> None:
    # 1) 连接被拒 → 可重试
    refused = OpenAICompatibleClient(base_url="http://127.0.0.1:9/v1", timeout=2.0)
    await scenario(
        "连接被拒（可重试）",
        refused,
        ErrorHandler(policy=RetryPolicy(max_attempts=3, base_delay=0.05, max_delay=0.2)),
    )

    # 2) 401 → 不可重试
    unauthorized = OpenAICompatibleClient(
        base_url="https://api.deepseek.com/v1",
        api_key="sk-invalid-key-for-demo",
        timeout=10.0,
    )
    await scenario(
        "401 鉴权失败（不可重试）",
        unauthorized,
        ErrorHandler(policy=RetryPolicy(max_attempts=3, base_delay=0.05)),
    )

    # 3) 熔断：连续失败到阈值后快速失败
    print("\n===== 熔断 =====")
    breaker = CircuitBreaker(failure_threshold=2, cooldown_seconds=30.0)
    handler = ErrorHandler(
        policy=RetryPolicy(max_attempts=1, base_delay=0.01), breaker=breaker
    )
    client = OpenAICompatibleClient(base_url="http://127.0.0.1:9/v1", timeout=1.0)

    async def one_call() -> None:
        await _one_attempt(client)

    for index in range(3):
        try:
            await handler.run(one_call, label="model")
        except CircuitOpenError as exc:
            print(f"第 {index + 1} 次调用: 熔断拒绝（未发请求）— {str(exc)[:60]}")
        except Exception as exc:  # noqa: BLE001
            print(f"第 {index + 1} 次调用: 失败 {type(exc).__name__}")
    print(f"熔断器状态: open={breaker.is_open} 连续失败={breaker.consecutive_failures}")
    await client.close()


if __name__ == "__main__":
    asyncio.run(main())

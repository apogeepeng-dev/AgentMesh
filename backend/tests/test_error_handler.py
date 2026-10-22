"""错误分类与重试单测（G 迭代）。

重点不在"能不能重试"，而在**边界**：
- 哪些错误重试只是把同一个错误再犯一次（401/400）；
- 流式已经吐字后重试会让用户看到重复正文；
- 有副作用的动作重试会重复执行；
- 预算与熔断要真的挡住请求。
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from app.runtime.core.error_handler import (
    CircuitBreaker,
    CircuitOpenError,
    ErrorHandler,
    ErrorKind,
    RetryPolicy,
    classify,
)
from app.runtime.core.runner.stream_adapter import StreamInterrupted


class HttpError(Exception):
    """模拟带状态码的上游错误（httpx.HTTPStatusError 的最小替身）。"""

    def __init__(self, status_code: int, message: str = "") -> None:
        super().__init__(message or f"HTTP {status_code}")
        self.status_code = status_code


class FakeTimeout(Exception):
    """按类名匹配的超时异常。"""


class ReadTimeout(Exception):
    """与 httpx.ReadTimeout 同名 → 应判可重试。"""


# ---------------- 分类 ----------------


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504])
def test_retryable_statuses(status: int) -> None:
    assert classify(HttpError(status)) is ErrorKind.RETRYABLE


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_fatal_statuses(status: int) -> None:
    """401 鉴权失败重试 3 次只是把同一个错误花 3 倍时间再犯一次。"""
    assert classify(HttpError(status)) is ErrorKind.FATAL


def test_timeout_is_retryable() -> None:
    assert classify(TimeoutError()) is ErrorKind.RETRYABLE
    assert classify(ReadTimeout("read timed out")) is ErrorKind.RETRYABLE


def test_context_overflow_is_its_own_kind() -> None:
    exc = HttpError(400, "This model's maximum context length is 65536 tokens")
    assert classify(exc) is ErrorKind.CONTEXT_OVERFLOW


def test_context_overflow_by_code_string() -> None:
    assert classify(HttpError(400, "context_length_exceeded")) is ErrorKind.CONTEXT_OVERFLOW


def test_unknown_error_defaults_to_fatal() -> None:
    """未知错误不猜重试——猜错的代价是重复副作用或浪费额度。"""
    assert classify(ValueError("boom")) is ErrorKind.FATAL


def test_cancelled_is_aborted_not_error() -> None:
    assert classify(asyncio.CancelledError()) is ErrorKind.ABORTED


def test_workflow_aborted_is_aborted() -> None:
    from app.workflows.runtime import WorkflowAborted

    assert classify(WorkflowAborted("stop")) is ErrorKind.ABORTED


def test_stream_interrupted_before_output_is_retryable() -> None:
    wrapped = StreamInterrupted(HttpError(503), emitted=False, chunk_count=0)
    assert classify(wrapped) is ErrorKind.RETRYABLE


def test_stream_interrupted_after_output_is_fatal() -> None:
    """★ 核心边界：已经吐字就不能重试，否则前端会看到重复正文。"""
    wrapped = StreamInterrupted(HttpError(503), emitted=True, chunk_count=3)
    assert classify(wrapped) is ErrorKind.FATAL


# ---------------- 重试行为 ----------------


def _handler(**kwargs: Any) -> tuple[ErrorHandler, list[float]]:
    delays: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    handler = ErrorHandler(**kwargs, sleep=fake_sleep)
    return handler, delays


async def test_retries_then_succeeds() -> None:
    handler, delays = _handler()
    attempts = {"n": 0}

    async def flaky() -> str:
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise HttpError(503)
        return "ok"

    assert await handler.run(flaky) == "ok"
    assert attempts["n"] == 3
    assert len(delays) == 2
    # 指数退避：0.4, 0.8
    assert delays == [0.4, 0.8]
    assert handler.retries_used == 2


async def test_fatal_error_not_retried() -> None:
    handler, delays = _handler()
    calls = {"n": 0}

    async def boom() -> None:
        calls["n"] += 1
        raise HttpError(401)

    with pytest.raises(HttpError):
        await handler.run(boom)
    assert calls["n"] == 1
    assert delays == []


async def test_tool_like_call_never_retried() -> None:
    """有副作用的调用即使错误可重试也只跑一次。"""
    handler, _ = _handler()
    calls = {"n": 0}

    async def side_effect() -> None:
        calls["n"] += 1
        raise HttpError(503)

    with pytest.raises(HttpError):
        await handler.run(side_effect, allow_retry=False)
    assert calls["n"] == 1


async def test_max_attempts_respected() -> None:
    handler, _ = _handler(policy=RetryPolicy(max_attempts=2))
    calls = {"n": 0}

    async def always_fail() -> None:
        calls["n"] += 1
        raise HttpError(503)

    with pytest.raises(HttpError):
        await handler.run(always_fail)
    assert calls["n"] == 2  # 首次 + 1 次重试


async def test_total_budget_caps_across_calls() -> None:
    """★ 预算跨调用累计：否则"每层各重试 3 次"会叠成 9 次真实请求。"""
    handler, _ = _handler(policy=RetryPolicy(max_attempts=3, total_budget=1))
    calls = {"n": 0}

    async def always_fail() -> None:
        calls["n"] += 1
        raise HttpError(503)

    with pytest.raises(HttpError):
        await handler.run(always_fail)
    assert calls["n"] == 2  # 首次 + 1 次重试（预算用尽）

    # 第二次调用：预算已为 0 → 一次就失败，不再重试
    calls["n"] = 0
    with pytest.raises(HttpError):
        await handler.run(always_fail)
    assert calls["n"] == 1


async def test_reset_restores_budget() -> None:
    handler, _ = _handler(policy=RetryPolicy(max_attempts=2, total_budget=1))
    with pytest.raises(HttpError):
        await handler.run(lambda: _raise(HttpError(503)))
    handler.reset()
    assert handler.budget_left == 1


async def _raise(exc: BaseException) -> None:
    raise exc


async def test_aborted_is_not_counted_as_failure() -> None:
    """用户主动停止不是错误，不该计入熔断失败。"""
    handler, _ = _handler()

    async def cancelled() -> None:
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await handler.run(cancelled)
    assert handler.breaker.consecutive_failures == 0


async def test_success_resets_breaker() -> None:
    handler, _ = _handler()
    handler.breaker.consecutive_failures = 3

    async def ok() -> str:
        return "ok"

    await handler.run(ok)
    assert handler.breaker.consecutive_failures == 0


# ---------------- 熔断 ----------------


def test_breaker_opens_after_threshold() -> None:
    now = {"t": 0.0}
    breaker = CircuitBreaker(
        failure_threshold=3, cooldown_seconds=10.0, _clock=lambda: now["t"]
    )
    for _ in range(3):
        breaker.record_failure()

    assert breaker.is_open is True
    assert breaker.allow() is False

    # 冷却结束后放行一次试探
    now["t"] = 10.5
    assert breaker.allow() is True


async def test_open_breaker_fails_fast_without_calling() -> None:
    now = {"t": 0.0}
    breaker = CircuitBreaker(
        failure_threshold=1, cooldown_seconds=60.0, _clock=lambda: now["t"]
    )
    handler, _ = _handler(breaker=breaker)
    breaker.record_failure()

    calls = {"n": 0}

    async def would_call() -> None:
        calls["n"] += 1

    with pytest.raises(CircuitOpenError):
        await handler.run(would_call)
    assert calls["n"] == 0  # 一次请求都没发出去


def test_describe_snapshot() -> None:
    handler, _ = _handler(policy=RetryPolicy(total_budget=5))
    handler.retries_used = 2
    info = handler.describe()
    assert info["retries_used"] == 2
    assert info["budget"] == 5
    assert info["breaker_open"] is False


# ---------------- 与 Agent 集成 ----------------


class ScriptedClient:
    """按脚本抛出/返回的假客户端（流式路径）。"""

    supports_streaming = True

    def __init__(self, script: list[Any]) -> None:
        self._script = list(script)
        self.calls = 0

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        self.calls += 1
        step = self._script.pop(0) if self._script else ("content", "done")
        kind, payload = step
        if kind == "raise":
            raise payload
        if kind == "partial_then_raise":
            yield {"choices": [{"index": 0, "delta": {"content": payload}}]}
            raise HttpError(503)
        yield {"choices": [{"index": 0, "delta": {"content": payload}}]}


def _make_agent(client: Any, **kwargs: Any) -> Any:
    from app.runtime.core.agent import Agent
    from app.runtime.event.bus import EventStreamProcessor
    from app.runtime.model.base import AgentModel
    from app.runtime.operator.base import ActionResult, Observation, Operator
    from app.runtime.tool.registry import ToolManager

    class NoopOperator(Operator):
        name = "noop"

        async def observe(self) -> Observation:
            return Observation(type="text", content="")

        async def execute(self, action: Any) -> ActionResult:
            return ActionResult(success=True)

    return Agent(
        instructions="test",
        model=AgentModel(id="deepseek-chat", provider="deepseek"),
        client=client,
        tool_manager=ToolManager(),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
        **kwargs,
    )


async def test_agent_retries_transient_error_then_succeeds() -> None:
    finished = json.dumps({"action_type": "finished", "answer": "好了"})
    client = ScriptedClient([("raise", HttpError(503)), ("content", finished)])
    delays: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    agent = _make_agent(
        client,
        error_handler=ErrorHandler(sleep=fake_sleep),
    )

    answer = await agent.run("测试")

    assert answer == "好了"
    assert client.calls == 2
    assert len(delays) == 1
    # 重试必须留痕（否则"多花了 2 次请求"事后无法解释）
    from app.runtime.event.events import EventType

    retries = [
        event.data
        for event in agent.event_stream.get_events_by_type(EventType.SYSTEM)
        if event.data.get("event") == "retry"
    ]
    assert retries and retries[0]["label"] == "model"
    assert retries[0]["kind"] == "retryable"


async def test_agent_does_not_retry_after_partial_output() -> None:
    """★ 已经吐字后失败：直接失败，不重试（否则用户看到重复正文）。"""
    client = ScriptedClient(
        [
            ("partial_then_raise", "半句话"),
            ("content", json.dumps({"action_type": "finished", "answer": "不该出现"})),
        ]
    )
    agent = _make_agent(client, error_handler=ErrorHandler(sleep=_no_sleep))

    with pytest.raises(StreamInterrupted):
        await agent.run("测试")

    assert client.calls == 1  # 没有第二次请求
    assert agent.controller.is_aborted is False
    # 截断要记进事件流
    from app.runtime.event.events import EventType

    interrupted = [
        event.data
        for event in agent.event_stream.get_events_by_type(EventType.SYSTEM)
        if event.data.get("event") == "stream_interrupted"
    ]
    assert interrupted and interrupted[0]["emitted"] is True


async def test_agent_does_not_retry_fatal_auth_error() -> None:
    client = ScriptedClient([("raise", HttpError(401)), ("content", "{}")])
    agent = _make_agent(client, error_handler=ErrorHandler(sleep=_no_sleep))

    with pytest.raises(StreamInterrupted):
        await agent.run("测试")
    assert client.calls == 1


async def _no_sleep(seconds: float) -> None:
    return None

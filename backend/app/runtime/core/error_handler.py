"""错误分类与重试策略（对应 PROJECT_PLAN §18 Runtime「错误处理」）。

## 为什么需要独立一层

裸 `try/except: retry` 有三个真问题：

1. **重试了不该重试的**：401 鉴权失败、400 参数错误，重试 3 次只是把同一个错误
   花 3 倍的时间再犯一次；上下文超长更是永远不会自己变短。
2. **重试了不能重试的**：流式已经吐出半段正文时重试，用户会看到同一段话两遍；
   工具调用/动作执行重试可能造成**重复副作用**（写两次文件、生成两张图）。
3. **无限重试没有账**：每层各自重试 3 次，叠起来就是 9 次真实请求。

所以这一层的核心不是"重试几次"，而是**分类**：

    RETRYABLE        429 / 5xx / 超时 / 连接中断 —— 等一会儿大概率会好
    CONTEXT_OVERFLOW 上下文超长 —— 只在**裁掉历史后**允许重试一次（F 迭代配合）
    FATAL            400 / 401 / 403 / 404 / 未知 —— 立刻失败，别浪费额度
    ABORTED          用户主动停止 —— 这不是错误，别计入失败率

外加两个账本：**每次运行的总重试预算** + **单进程熔断器**（连续失败就快速失败，
避免在一次故障里把所有请求都打满）。

## 边界说明（不夸大）
熔断器是**进程内**状态，多副本部署时各自独立；要做全局熔断需要共享存储（如 Redis）。
这一点写进文档，不声称分布式熔断。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, TypeVar

T = TypeVar("T")

#: 值得等一会儿再试的 HTTP 状态
RETRYABLE_STATUS = frozenset({408, 409, 425, 429, 500, 502, 503, 504})
#: 不值得重试的 HTTP 状态（重试只是把同一个错误再犯一次）
FATAL_STATUS = frozenset({400, 401, 402, 403, 404, 405, 413, 422})

#: 上下文超长的特征串（不同供应商措辞不同，命中任一即可）
_CONTEXT_OVERFLOW_HINTS = (
    "context_length_exceeded",
    "maximum context length",
    "context window",
    "too many tokens",
    "prompt is too long",
)

#: 可重试的异常类型名（避免对具体 SDK 产生硬依赖，按名字匹配）
_RETRYABLE_EXC_NAMES = frozenset(
    {
        "TimeoutException",
        "ReadTimeout",
        "WriteTimeout",
        "ConnectTimeout",
        "PoolTimeout",
        "ConnectError",
        "ReadError",
        "WriteError",
        "RemoteProtocolError",
        "NetworkError",
        "APIConnectionError",
        "APITimeoutError",
        "ServiceUnavailableError",
        "RateLimitError",
    }
)


class ErrorKind(StrEnum):
    """错误分类。"""

    RETRYABLE = "retryable"
    CONTEXT_OVERFLOW = "context_overflow"
    FATAL = "fatal"
    ABORTED = "aborted"


def _status_of(exc: BaseException) -> int | None:
    """尽力取出 HTTP 状态码（httpx / openai / 自定义异常都覆盖）。"""
    for attr in ("status_code", "http_status", "code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int) and 100 <= value <= 599:
            return value
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    if isinstance(status, int):
        return status
    return None


def _message_of(exc: BaseException) -> str:
    parts = [str(exc)]
    response = getattr(exc, "response", None)
    text = getattr(response, "text", None)
    if isinstance(text, str):
        parts.append(text)
    return " ".join(parts).lower()


def classify(exc: BaseException) -> ErrorKind:
    """把异常归类为四种之一。默认 **FATAL**（未知错误不猜重试）。"""
    from app.runtime.core.runner.stream_adapter import StreamInterrupted
    from app.workflows.runtime import WorkflowAborted

    if isinstance(exc, WorkflowAborted):
        return ErrorKind.ABORTED

    # 流式中断：已输出内容就不能重试（否则前端会看到重复正文）
    if isinstance(exc, StreamInterrupted):
        return ErrorKind.FATAL if exc.emitted else classify(exc.original)

    if isinstance(exc, asyncio.CancelledError):
        return ErrorKind.ABORTED
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return ErrorKind.RETRYABLE

    message = _message_of(exc)
    if any(hint in message for hint in _CONTEXT_OVERFLOW_HINTS):
        return ErrorKind.CONTEXT_OVERFLOW

    status = _status_of(exc)
    if status is not None:
        if status in FATAL_STATUS:
            return ErrorKind.FATAL
        if status in RETRYABLE_STATUS or status >= 500:
            return ErrorKind.RETRYABLE
        return ErrorKind.FATAL

    # 按类名匹配网络类异常（含其基类名）
    for klass in type(exc).__mro__:
        if klass.__name__ in _RETRYABLE_EXC_NAMES:
            return ErrorKind.RETRYABLE
    return ErrorKind.FATAL


@dataclass
class RetryPolicy:
    """重试策略。``total_budget`` 是**单次运行**的总重试次数上限。"""

    max_attempts: int = 3
    base_delay: float = 0.4
    max_delay: float = 4.0
    #: 单次运行允许的总重试次数（跨多次调用累计）。防止"每层各重试 3 次"叠成 9 次。
    total_budget: int = 3

    def delay_for(self, attempt: int) -> float:
        """第 ``attempt`` 次重试前等待多久（attempt 从 1 开始）。"""
        return min(self.base_delay * (2 ** (attempt - 1)), self.max_delay)


@dataclass
class CircuitBreaker:
    """单进程熔断器：连续失败到阈值就快速失败，冷却后再放行一次试探。

    状态：``consecutive_failures`` / ``opened_at``。半开策略简化为"冷却结束后
    放行一次"，失败会立刻重新打开。
    """

    failure_threshold: int = 5
    cooldown_seconds: float = 30.0
    consecutive_failures: int = 0
    opened_at: float | None = None
    _clock: Callable[[], float] = field(default=time.monotonic, repr=False)

    @property
    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if self._clock() - self.opened_at >= self.cooldown_seconds:
            return False  # 冷却结束，允许试探
        return True

    def allow(self) -> bool:
        return not self.is_open

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.opened_at = self._clock()


class CircuitOpenError(RuntimeError):
    """熔断打开期间拒绝发起调用。"""


class RetryBudgetExceeded(RuntimeError):
    """本次运行的重试预算用尽。"""


class ErrorHandler:
    """按分类决定重试，并维护预算与熔断。"""

    def __init__(
        self,
        policy: RetryPolicy | None = None,
        breaker: CircuitBreaker | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        on_retry: Callable[[str, int, BaseException], None] | None = None,
    ) -> None:
        self.policy = policy or RetryPolicy()
        self.breaker = breaker or CircuitBreaker()
        self._sleep = sleep
        #: 重试时的回调（用于发事件/打点）。Agent 会把它接到事件流上。
        self.on_retry = on_retry
        #: 本次运行已经用掉的重试次数
        self.retries_used = 0

    def reset(self) -> None:
        """每次任务开始调用：重置预算（熔断器状态**不**重置，它是跨任务的）。"""
        self.retries_used = 0

    @property
    def budget_left(self) -> int:
        return max(0, self.policy.total_budget - self.retries_used)

    async def run(
        self,
        fn: Callable[[], Awaitable[T]],
        *,
        label: str = "call",
        allow_retry: bool = True,
    ) -> T:
        """执行 ``fn``，按策略重试。

        ``allow_retry=False`` 用于**有副作用**的调用（工具/动作）：
        仍会记录熔断器的失败，但绝不重试（重试可能造成重复副作用）。
        """
        if not self.breaker.allow():
            raise CircuitOpenError(
                f"熔断器已打开（连续失败 {self.breaker.consecutive_failures} 次），"
                f"快速失败以免继续打满下游：{label}"
            )

        attempt = 1
        while True:
            try:
                result = await fn()
            except Exception as exc:
                kind = classify(exc)
                if kind is ErrorKind.ABORTED:
                    raise
                self.breaker.record_failure()
                if not self._should_retry(kind, allow_retry, attempt):
                    raise
                self.retries_used += 1
                delay = self.policy.delay_for(attempt)
                if self.on_retry is not None:
                    self.on_retry(label, attempt, exc)
                await self._sleep(delay)
                attempt += 1
                continue
            self.breaker.record_success()
            return result

    def _should_retry(self, kind: ErrorKind, allow_retry: bool, attempt: int) -> bool:
        if not allow_retry:
            # 有副作用的调用：即使错误本身"可重试"也不重试
            return False
        if kind is not ErrorKind.RETRYABLE:
            # CONTEXT_OVERFLOW 由上层"裁剪后重试一次"处理（F 迭代），这里不盲目重试
            return False
        if attempt >= self.policy.max_attempts:
            return False
        if self.retries_used >= self.policy.total_budget:
            return False
        return True

    def describe(self) -> dict[str, Any]:
        """给事件流/Trace 用的快照。"""
        return {
            "retries_used": self.retries_used,
            "budget": self.policy.total_budget,
            "max_attempts": self.policy.max_attempts,
            "breaker_open": self.breaker.is_open,
            "consecutive_failures": self.breaker.consecutive_failures,
        }

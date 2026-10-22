"""Agent 生命周期钩子（对应 PROJECT_PLAN §18「Hook」）。

## 设计取向：消费驱动（consumer-driven），组合优先

不做一个 `BaseAgentHook` 抽象基类让人继承——那会逼调用方为"只想记一条日志"
实现五个空方法，而且继承链一改就全崩。这里是一组**可选回调**：

    hooks = AgentHooks(on_finish=lambda answer: print(answer))

只设置你要的那个，其余为 ``None``，不产生任何调用开销。

需要多个钩子时用 :meth:`AgentHooks.combine` **组合**，而不是多继承：
组合后的钩子按传入顺序依次执行，谁抛异常都不影响别人、更不影响主流程。

## 一条纪律：钩子不能拖垮任务

观测类代码（打点、上报、写日志）出错是**很常见的**（网络、序列化、字段缺失）。
如果钩子抛异常就让整个任务失败，那是把观测成本转嫁给用户。所以这里统一 catch，
并交给 ``on_hook_error`` 回调（默认丢弃）。这条规则由测试钉住。
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.runtime.operator.base import Action

AsyncHook = Callable[..., Awaitable[None]]
SyncHook = Callable[..., None]


@dataclass
class AgentHooks:
    """可选的 Agent 生命周期回调。全部可为 ``None``。"""

    #: 运行开始（goal）
    on_run_start: SyncHook | AsyncHook | None = None
    #: 每轮模型调用结束（iteration, parsed_response）
    on_think: SyncHook | AsyncHook | None = None
    #: 动作执行前（action）
    before_action: SyncHook | AsyncHook | None = None
    #: 动作执行后（action, error 或 None）
    after_action: SyncHook | AsyncHook | None = None
    #: 正常运行结束（final_answer）
    on_finish: SyncHook | AsyncHook | None = None
    #: 运行异常结束（exception）
    on_error: SyncHook | AsyncHook | None = None
    #: 钩子自身抛异常时的回调（默认静默）
    on_hook_error: SyncHook | AsyncHook | None = None

    def combine(self, *others: AgentHooks | None) -> AgentHooks:
        """把多个钩子组合成一个（按顺序执行，互不影响）。"""
        chain = [self, *(hook for hook in others if hook is not None)]
        if len(chain) == 1:
            return self

        def fan_out(name: str) -> Any | None:
            callbacks = [
                getattr(hook, name) for hook in chain if getattr(hook, name) is not None
            ]
            if not callbacks:
                return None

            async def invoke(*args: Any) -> None:
                for callback in callbacks:
                    await _invoke_safely(callback, args, chain, name)

            return invoke

        names = (
            "on_run_start",
            "on_think",
            "before_action",
            "after_action",
            "on_finish",
            "on_error",
            "on_hook_error",
        )
        return AgentHooks(**{name: fan_out(name) for name in names})


async def _invoke_safely(
    callback: Callable[..., Any],
    args: tuple[Any, ...],
    chain: list[AgentHooks],
    name: str,
) -> None:
    """调用一个钩子，吞掉它自己的异常（转交给 on_hook_error）。"""
    try:
        result = callback(*args)
        if inspect.isawaitable(result):
            await result
    except Exception as exc:  # noqa: BLE001 - 钩子异常不该传播
        if name == "on_hook_error":
            return
        for hook in chain:
            handler = hook.on_hook_error
            if handler is None:
                continue
            try:
                handled = handler(name, exc)
                if inspect.isawaitable(handled):
                    await handled
            except Exception:  # noqa: BLE001 - 兜底，绝不冒泡
                continue


async def call_hook(
    callback: Callable[..., Any] | None,
    *args: Any,
    hooks: AgentHooks | None = None,
    name: str = "",
) -> None:
    """安全地调用一个钩子（Agent 内部统一走这里）。"""
    if callback is None:
        return
    try:
        result = callback(*args)
        if inspect.isawaitable(result):
            await result
    except Exception as exc:  # noqa: BLE001
        if hooks is not None and hooks.on_hook_error is not None and name != "on_hook_error":
            try:
                handled = hooks.on_hook_error(name, exc)
                if inspect.isawaitable(handled):
                    await handled
            except Exception:  # noqa: BLE001
                pass


__all__ = ["Action", "AgentHooks", "call_hook"]

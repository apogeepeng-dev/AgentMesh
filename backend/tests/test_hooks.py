"""AgentHooks 单测（G 迭代）。

两条要钉住的规则：
1. 只调用消费方**设置了**的回调（消费驱动，不强制实现空方法）；
2. **钩子抛异常不能拖垮任务**——观测代码出错是常态，那是观测成本不该转嫁给用户。
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from app.runtime.core.hooks import AgentHooks, call_hook
from app.runtime.core.observable_hooks import build_observable_hooks
from app.runtime.core.runner.stream_adapter import StreamInterrupted
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType


class Recorder:
    """记录钩子调用顺序。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def hook(self, name: str):  # type: ignore[no-untyped-def]
        def record(*args: Any) -> None:
            self.calls.append((name, args))

        return record

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]


# ---------------- call_hook：安全调用 ----------------


async def test_call_hook_ignores_none() -> None:
    await call_hook(None, "x")  # 不应抛错


async def test_call_hook_supports_sync_and_async() -> None:
    seen: list[str] = []

    async def async_hook(value: str) -> None:
        seen.append(f"async:{value}")

    await call_hook(async_hook, "a")
    await call_hook(lambda value: seen.append(f"sync:{value}"), "b")

    assert seen == ["async:a", "sync:b"]


async def test_hook_exception_is_swallowed() -> None:
    """钩子出错不能冒泡到主流程。"""
    await call_hook(lambda: (_ for _ in ()).throw(RuntimeError("观测炸了")))


async def test_hook_error_reported_to_on_hook_error() -> None:
    errors: list[tuple[str, BaseException]] = []

    def on_hook_error(name: str, exc: BaseException) -> None:
        errors.append((name, exc))

    hooks = AgentHooks(on_hook_error=on_hook_error)

    await call_hook(
        lambda: (_ for _ in ()).throw(RuntimeError("boom")),
        hooks=hooks,
        name="on_finish",
    )

    assert errors and errors[0][0] == "on_finish"
    assert isinstance(errors[0][1], RuntimeError)


async def test_on_hook_error_itself_failing_is_safe() -> None:
    hooks = AgentHooks(on_hook_error=lambda *a: (_ for _ in ()).throw(RuntimeError("x")))
    await call_hook(
        lambda: (_ for _ in ()).throw(RuntimeError("boom")),
        hooks=hooks,
        name="on_finish",
    )  # 不应抛错


# ---------------- combine：组合而非继承 ----------------


async def test_combine_runs_all_hooks_in_order() -> None:
    first = Recorder()
    second = Recorder()

    combined = AgentHooks(on_finish=first.hook("a")).combine(
        AgentHooks(on_finish=second.hook("b"))
    )
    await combined.on_finish("done")  # type: ignore[misc]

    assert first.names() == ["a"]
    assert second.names() == ["b"]


async def test_combine_keeps_only_set_callbacks() -> None:
    combined = AgentHooks(on_finish=lambda a: None).combine(AgentHooks(on_error=lambda e: None))

    assert combined.on_finish is not None
    assert combined.on_error is not None
    assert combined.on_run_start is None
    assert combined.before_action is None


async def test_combine_one_failing_does_not_block_others() -> None:
    recorder = Recorder()
    combined = AgentHooks(
        on_finish=lambda *a: (_ for _ in ()).throw(RuntimeError("坏钩子"))
    ).combine(AgentHooks(on_finish=recorder.hook("good")))

    await combined.on_finish("done")  # type: ignore[misc]
    assert recorder.names() == ["good"]


def test_combine_with_none_is_noop() -> None:
    hooks = AgentHooks(on_finish=lambda a: None)
    assert hooks.combine(None) is hooks


# ---------------- 与 Agent 集成 ----------------


class OneShotClient:
    supports_streaming = True

    def __init__(self, content: str) -> None:
        self._content = content
        self.calls = 0

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        self.calls += 1
        yield {"choices": [{"index": 0, "delta": {"content": self._content}}]}


async def test_observable_hooks_emit_semantic_events() -> None:
    stream = EventStreamProcessor()
    hooks = build_observable_hooks(stream)

    await call_hook(hooks.on_run_start, "hello")
    await call_hook(
        hooks.on_think,
        SimpleNamespace(content="答案", reasoning_content="思考", tool_calls=[1, 2]),
    )
    await call_hook(
        hooks.before_action,
        SimpleNamespace(type="generate_image", inputs={"prompt": "x"}),
    )
    await call_hook(hooks.after_action, SimpleNamespace(type="generate_image"), None)
    await call_hook(hooks.on_finish, "done")

    hook_events = [
        event
        for event in stream.get_events_by_type(EventType.SYSTEM)
        if event.data.get("event") == "hook"
    ]
    assert [event.data["hook"] for event in hook_events] == [
        "on_run_start",
        "on_think",
        "before_action",
        "after_action",
        "on_finish",
    ]
    assert hook_events[1].data["tool_calls"] == 2
    assert hook_events[1].data["reasoning_chars"] == 2


def _agent(hooks: AgentHooks | None, content: str) -> Any:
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
        instructions="t",
        model=AgentModel(id="deepseek-chat", provider="deepseek"),
        client=OneShotClient(content),
        tool_manager=ToolManager(),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
        hooks=hooks,
    )


async def test_agent_calls_run_start_think_finish() -> None:
    recorder = Recorder()
    agent = _agent(
        AgentHooks(
            on_run_start=recorder.hook("start"),
            on_think=recorder.hook("think"),
            on_finish=recorder.hook("finish"),
        ),
        json.dumps({"action_type": "finished", "answer": "完成"}),
    )

    answer = await agent.run("你好")

    assert answer == "完成"
    assert recorder.names() == ["start", "think", "finish"]
    assert recorder.calls[0][1] == ("你好",)
    assert recorder.calls[2][1] == ("完成",)


async def test_agent_calls_before_and_after_action() -> None:
    recorder = Recorder()
    # 先要求一个动作，再收尾
    content = json.dumps({"action_type": "noop", "inputs": {}})
    agent = _agent(
        AgentHooks(
            before_action=recorder.hook("before"),
            after_action=recorder.hook("after"),
        ),
        content,
    )
    agent.max_iterations = 1

    await agent.run("做点事")

    # 动作执行前后各一次（max_iterations=1，只执行一个动作）
    assert recorder.names() == ["before", "after"]
    after = [args for name, args in recorder.calls if name == "after"]
    # after_action 一定收到 (action, error)；正常执行时 error 为 None
    assert after[0][1] is None


async def test_agent_calls_on_error_and_does_not_swallow() -> None:
    errors: list[BaseException] = []

    class BoomClient:
        supports_streaming = True

        async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
            raise RuntimeError("模型炸了")
            yield {}  # pragma: no cover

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

    agent = Agent(
        instructions="t",
        model=AgentModel(id="deepseek-chat", provider="deepseek"),
        client=BoomClient(),
        tool_manager=ToolManager(),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
        hooks=AgentHooks(on_error=lambda exc: errors.append(exc)),
    )

    with pytest.raises(StreamInterrupted):
        await agent.run("你好")

    assert errors, "on_error 应该被调用"
    assert agent.hooks is not None


async def test_hook_failure_does_not_break_the_run() -> None:
    """钩子里有 bug 也要把任务跑完。"""
    agent = _agent(
        AgentHooks(
            on_run_start=lambda *a: (_ for _ in ()).throw(RuntimeError("钩子坏了")),
            on_finish=lambda *a: (_ for _ in ()).throw(RuntimeError("钩子也坏了")),
        ),
        json.dumps({"action_type": "finished", "answer": "仍然完成"}),
    )

    assert await agent.run("你好") == "仍然完成"

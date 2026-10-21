"""任务停止 / 中止链路单测。

覆盖四层检查点：状态机守卫 → 流式 chunk 间隙 → 每个工具调用之前 → 服务层/API。
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from app.api.deps import get_agent_service, get_dao_factory
from app.dao.entities import TaskStatus
from app.dao.factory import InMemoryDAOFactory
from app.main import app
from app.runtime.core.agent import Agent
from app.runtime.core.execution_controller import AgentStatus, ExecutionController
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.operator.base import Action, ActionResult, Observation, Operator
from app.runtime.tool.base import Tool, ToolCall
from app.runtime.tool.registry import ToolManager
from app.services.agent_service import AgentService

# ---------------- 状态机守卫 ----------------


def test_abort_returns_true_when_running() -> None:
    controller = ExecutionController()
    controller.start()
    assert controller.abort() is True
    assert controller.status is AgentStatus.ABORTED
    assert controller.should_abort() is True
    assert controller.abort_event.is_set() is True


def test_abort_is_idempotent() -> None:
    controller = ExecutionController()
    controller.start()
    controller.abort()
    # 第二次中止没有改变状态，但信号仍是 set（已中止）
    assert controller.abort() is False
    assert controller.abort_event.is_set() is True


def test_abort_is_noop_after_finish() -> None:
    """已完成的任务不应被"停止"改写成 aborted —— 否则落库状态会倒退。"""
    controller = ExecutionController()
    controller.start()
    controller.finish()

    assert controller.abort() is False
    assert controller.status is AgentStatus.FINISHED
    assert controller.abort_event.is_set() is False


def test_abort_is_noop_after_error() -> None:
    controller = ExecutionController()
    controller.start()
    controller.fail("boom")

    assert controller.abort() is False
    assert controller.status is AgentStatus.ERROR


def test_start_clears_previous_abort_signal() -> None:
    controller = ExecutionController()
    controller.start()
    controller.abort()
    controller.start()  # 终端态允许重新开始

    assert controller.abort_event.is_set() is False
    assert controller.status is AgentStatus.EXECUTING


# ---------------- 测试替身 ----------------


class SlowStreamingClient(ModelClient):
    """逐片产出、每片让出一次事件循环的流式客户端（便于中途插入中止）。"""

    supports_streaming = True

    def __init__(self, chunks: list[dict[str, Any]], delay: float = 0.0) -> None:
        self._chunks = chunks
        self._delay = delay
        self.yielded = 0

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
        raise AssertionError("流式路径不应调用 chat()")

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        for chunk in self._chunks:
            if self._delay:
                await asyncio.sleep(self._delay)
            self.yielded += 1
            yield chunk


class CountingOperator(Operator):
    name = "counting"

    def __init__(self) -> None:
        self.actions: list[Action] = []

    async def observe(self) -> Observation:
        return Observation(type="text", content="state")

    async def execute(self, action: Action) -> ActionResult:
        self.actions.append(action)
        return ActionResult(success=True)


def _content_chunk(text: str, finish_reason: str | None = None) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": finish_reason}]}


def _text_chunks(text: str, per_chunk: int = 1) -> list[dict[str, Any]]:
    pieces = [text[i : i + per_chunk] for i in range(0, len(text), per_chunk)]
    return [_content_chunk(p) for p in pieces] + [_content_chunk("", "stop")]


def _tool_call_chunks(name: str = "echo") -> list[dict[str, Any]]:
    return [
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "function": {"name": name, "arguments": "{}"},
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }
    ]


def _build_agent(client: ModelClient, tool_manager: ToolManager | None = None) -> Agent:
    return Agent(
        instructions="test",
        model=AgentModel(id="mock", provider="mock"),
        client=client,
        tool_manager=tool_manager or ToolManager(),
        operator=CountingOperator(),
        event_stream=EventStreamProcessor(),
    )


# ---------------- 流式 chunk 级中止 ----------------


async def test_abort_stops_streaming_midway() -> None:
    """长回答不该等生成完才停：停止后下一个 chunk 就跳出循环。"""
    text = "这是一段很长的回答，" * 20
    client = SlowStreamingClient(_text_chunks(text))
    agent = _build_agent(client)

    seen = {"n": 0}

    def abort_after_two(event: Any) -> None:
        if event.type is EventType.ASSISTANT_STREAMING_MESSAGE:
            seen["n"] += 1
            if seen["n"] == 2:
                agent.abort()

    agent.event_stream.subscribe(abort_after_two)
    await agent.run("go")

    streaming = agent.event_stream.get_events_by_type(EventType.ASSISTANT_STREAMING_MESSAGE)
    # 第 2 片之后中止：第 3 片及以后都不应再产出
    assert len(streaming) == 2
    assert client.yielded < len(_text_chunks(text))
    assert agent.status is AgentStatus.ABORTED
    # 中止后不应有最终答案
    assert agent.event_stream.get_events_by_type(EventType.FINAL_ANSWER) == []


async def test_abort_mid_stream_does_not_execute_actions() -> None:
    """半截模型输出不能被拿去执行动作——副作用无法撤销。"""
    chunk = _content_chunk(json.dumps({"action_type": "click", "inputs": {"x": 1}}))
    client = SlowStreamingClient([chunk, _content_chunk("", "stop")])
    operator = CountingOperator()

    agent = Agent(
        instructions="test",
        model=AgentModel(id="mock", provider="mock"),
        client=client,
        tool_manager=ToolManager(),
        operator=operator,
        event_stream=EventStreamProcessor(),
    )

    def abort_on_first_chunk(event: Any) -> None:
        if event.type is EventType.ASSISTANT_STREAMING_MESSAGE:
            agent.abort()

    agent.event_stream.subscribe(abort_on_first_chunk)
    await agent.run("go")

    assert operator.actions == []
    assert agent.status is AgentStatus.ABORTED


# ---------------- 工具级中止 ----------------


async def test_abort_prevents_tool_execution_entirely() -> None:
    executed: list[str] = []

    async def echo(**kwargs: Any) -> str:
        executed.append("echo")
        return "ok"

    manager = ToolManager([Tool(name="echo", description="", parameters={}, function=echo)])
    client = SlowStreamingClient(_tool_call_chunks() + _text_chunks("done"))
    agent = _build_agent(client, manager)

    def abort_on_assistant(event: Any) -> None:
        if event.type is EventType.ASSISTANT_MESSAGE:
            agent.abort()

    agent.event_stream.subscribe(abort_on_assistant)
    await agent.run("call tool")

    assert executed == []
    assert agent.event_stream.get_events_by_type(EventType.TOOL_CALL) == []


async def test_abort_skips_remaining_tools_in_batch() -> None:
    """一批 tool_calls 里已中止时，剩下的不再执行。"""
    executed: list[str] = []

    def _make_tool(name: str) -> Tool:
        async def run(**kwargs: Any) -> str:
            executed.append(name)
            return name

        return Tool(name=name, description="", parameters={}, function=run)

    manager = ToolManager([_make_tool("t1"), _make_tool("t2")])

    batch = [
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {"index": 0, "id": "c1", "function": {"name": "t1", "arguments": "{}"}},
                            {"index": 1, "id": "c2", "function": {"name": "t2", "arguments": "{}"}},
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }
    ]
    client = SlowStreamingClient(batch)
    agent = _build_agent(client, manager)

    def abort_on_first_tool_call(event: Any) -> None:
        if event.type is EventType.TOOL_CALL:
            agent.abort()

    agent.event_stream.subscribe(abort_on_first_tool_call)
    await agent.run("batch")

    # 第一个工具开始执行（TOOL_CALL 已发出并触发中止），第二个被跳过
    assert executed == ["t1"]
    assert len(agent.event_stream.get_events_by_type(EventType.TOOL_CALL)) == 1


# ---------------- 服务层 ----------------


def _service_client_factory(text: str):  # type: ignore[no-untyped-def]
    def factory(model: Any) -> ModelClient:
        return SlowStreamingClient(_text_chunks(text), delay=0.005)

    return factory


async def _wait_for_status(
    dao: InMemoryDAOFactory, task_id: str, expected: TaskStatus, timeout: float = 3.0
) -> TaskStatus:
    deadline = asyncio.get_running_loop().time() + timeout
    status = TaskStatus.PENDING
    while asyncio.get_running_loop().time() < deadline:
        task = await dao.task_repository().get(task_id)
        if task is not None:
            status = task.status
            if status is expected:
                return status
        await asyncio.sleep(0.01)
    return status


async def test_stop_task_marks_task_aborted() -> None:
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=_service_client_factory("很长的一段回答" * 30))
    task = await service.create_task("分析一下这个问题")
    await service.run_task(task.id)

    await asyncio.sleep(0.02)  # 让运行真正开始
    stopped_task, aborted = await service.stop_task(task.id)

    assert stopped_task.id == task.id
    assert aborted is True
    assert await _wait_for_status(dao, task.id, TaskStatus.ABORTED) is TaskStatus.ABORTED


async def test_stop_task_is_idempotent_and_keeps_aborted() -> None:
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=_service_client_factory("回答" * 40))
    task = await service.create_task("分析一下这个问题")
    await service.run_task(task.id)
    await asyncio.sleep(0.02)

    await service.stop_task(task.id)
    assert await _wait_for_status(dao, task.id, TaskStatus.ABORTED) is TaskStatus.ABORTED

    # 再停一次：已经是 aborted，不应报错也不应改状态
    _, again = await service.stop_task(task.id)
    assert again is False
    stored = await dao.task_repository().get(task.id)
    assert stored is not None
    assert stored.status is TaskStatus.ABORTED


async def test_stop_unknown_task_raises() -> None:
    service = AgentService(InMemoryDAOFactory())
    with pytest.raises(KeyError):
        await service.stop_task("nope")


async def test_stop_never_run_task_does_not_change_status() -> None:
    dao = InMemoryDAOFactory()
    service = AgentService(dao)
    task = await service.create_task("还没跑")

    stopped, aborted = await service.stop_task(task.id)

    assert aborted is False
    assert stopped.status is TaskStatus.PENDING


async def test_stop_finished_task_does_not_change_status() -> None:
    """已完成的任务点停止，状态必须保持 finished。"""
    dao = InMemoryDAOFactory()

    class ImmediateClient(ModelClient):
        async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps({"action_type": "finished", "answer": "done"})
                        },
                        "finish_reason": "stop",
                    }
                ]
            }

    service = AgentService(dao, client_factory=lambda model: ImmediateClient())
    task = await service.create_task("分析这个")
    await service.run_task(task.id)
    assert await _wait_for_status(dao, task.id, TaskStatus.FINISHED) is TaskStatus.FINISHED

    _, aborted = await service.stop_task(task.id)

    assert aborted is False
    stored = await dao.task_repository().get(task.id)
    assert stored is not None
    assert stored.status is TaskStatus.FINISHED


async def test_abort_emits_system_audit_event() -> None:
    """停止操作要在事件流里留下可回放的审计痕迹。"""
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=_service_client_factory("回答" * 40))
    task = await service.create_task("分析一下")
    await service.run_task(task.id)
    await asyncio.sleep(0.02)

    await service.stop_task(task.id)
    await _wait_for_status(dao, task.id, TaskStatus.ABORTED)

    events = await service.replay(task.id, after_seq=0)
    stop_events = [
        e for e in events if e.type == "system" and e.data.get("event") == "stop_requested"
    ]
    assert len(stop_events) == 1
    assert stop_events[0].data["reason"] == "user"


# ---------------- API ----------------


@pytest.fixture
async def api_client():
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=_service_client_factory("很长的一段回答" * 30))
    app.dependency_overrides[get_agent_service] = lambda: service
    app.dependency_overrides[get_dao_factory] = lambda: dao
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c, dao, service
    app.dependency_overrides.clear()


async def test_stop_endpoint_returns_202(api_client: Any) -> None:
    client, _dao, service = api_client
    resp = await client.post("/api/tasks", json={"goal": "分析一下这个问题"})
    task_id = resp.json()["id"]
    await client.post(f"/api/tasks/{task_id}/run")
    await asyncio.sleep(0.02)

    resp = await client.post(f"/api/tasks/{task_id}/stop")

    assert resp.status_code == 202
    assert resp.json()["id"] == task_id


async def test_stop_endpoint_404_for_unknown_task(api_client: Any) -> None:
    client, _dao, _service = api_client
    resp = await client.post("/api/tasks/does-not-exist/stop")
    assert resp.status_code == 404


async def test_stop_endpoint_on_pending_task_is_202(api_client: Any) -> None:
    """从未运行的任务：请求合法（幂等），但状态不变。"""
    client, _dao, _service = api_client
    resp = await client.post("/api/tasks", json={"goal": "还没跑"})
    task_id = resp.json()["id"]

    resp = await client.post(f"/api/tasks/{task_id}/stop")

    assert resp.status_code == 202
    assert resp.json()["status"] == "pending"


def test_tool_call_helper_is_well_formed() -> None:
    """确保测试替身构造的 chunk 形状正确（防止测试自己写错协议）。"""
    chunk = _tool_call_chunks()[0]
    call = chunk["choices"][0]["delta"]["tool_calls"][0]
    assert call["index"] == 0
    assert call["function"]["name"] == "echo"
    assert isinstance(call["function"]["arguments"], str)
    assert ToolCall(name="echo", arguments={}).name == "echo"

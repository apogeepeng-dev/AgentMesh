"""AgentService 桥接单测：mock 模型跑通 Task → Agent → 事件落库 + 推流。"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from app.dao.entities import TaskStatus
from app.dao.factory import InMemoryDAOFactory
from app.runtime.event.bus import is_streaming_event_type
from app.runtime.event.events import EventType
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.services.agent_service import AgentService


class MockModelClient(ModelClient):
    """按脚本顺序返回响应的 mock 模型客户端。"""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses
        self.calls: list[dict[str, Any]] = []

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(request)
        if not self.responses:
            raise RuntimeError("MockModelClient: no more responses")
        return self.responses.pop(0)


class FailingClient(ModelClient):
    """总是抛异常的客户端，用于验证错误路径。"""

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("model boom")


def _finished_response(answer: str) -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {"content": json.dumps({"action_type": "finished", "answer": answer})},
                "finish_reason": "stop",
            }
        ]
    }


def _client_factory(answer: str) -> Callable[[AgentModel], ModelClient]:
    def factory(model: AgentModel) -> ModelClient:
        return MockModelClient([_finished_response(answer)])

    return factory


async def _drain(queue) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        item = await queue.get()
        if item is None:
            return events
        events.append(item)


async def test_create_task() -> None:
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=_client_factory("x"))
    task = await service.create_task("测试目标")
    stored = await dao.task_repository().get(task.id)
    assert stored is not None
    assert stored.status is TaskStatus.PENDING


async def test_run_task_streams_and_persists() -> None:
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=_client_factory("任务完成"))
    task = await service.create_task("测试任务")
    await service.run_task(task.id)

    events = await _drain(service.get_queue(task.id))

    types = [e["type"] for e in events]
    assert "user_message" in types
    assert "final_answer" in types
    assert "agent_run_end" in types

    final = next(e for e in events if e["type"] == "final_answer")
    assert final["data"]["content"] == "任务完成"

    stored = await dao.task_repository().get(task.id)
    assert stored is not None
    assert stored.status is TaskStatus.FINISHED

    # 契约：SSE 流 = durable + streaming；回放只有 durable。
    # 流式增量不落库（整段内容由 assistant_message 承载，逐字回放没必要且拖慢重连），
    # 所以 durable 事件的 seq 会**有空洞**——after 游标仍按 seq 单调过滤，语义不变。
    streaming = [
        e for e in events if is_streaming_event_type(EventType(e["type"]))
    ]
    assert streaming, "mock 客户端也走流式主路径，应至少产生一条流式事件"
    durable = [
        e for e in events if not is_streaming_event_type(EventType(e["type"]))
    ]

    replayed = await service.replay(task.id, after_seq=0)
    assert [e.id for e in replayed] == [e["id"] for e in durable]
    assert [e.seq for e in replayed] == [e["seq"] for e in durable]

    # after_seq 过滤：以第 3 条 durable 事件的 seq 为游标
    cursor = durable[2]["seq"]
    tail = await service.replay(task.id, after_seq=cursor)
    assert [e.seq for e in tail] == [e["seq"] for e in durable[3:]]


async def test_run_task_error_marks_task_error() -> None:
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=lambda model: FailingClient())
    task = await service.create_task("会失败的任务")
    await service.run_task(task.id)

    await _drain(service.get_queue(task.id))

    stored = await dao.task_repository().get(task.id)
    assert stored is not None
    assert stored.status is TaskStatus.ERROR


async def test_stream_seq_is_the_same_cursor_as_replay_seq() -> None:
    """断线重连回归：SSE 上的 seq 必须与回放的 seq 是**同一套编号**。

    这是上线流式事件后暴露的真实缺陷：推流方原来自己按"所有事件"编号
    （流式事件也占号），而落库方按"只落库的事件"编号。客户端的 last_seq
    落在流式编号里，拿去当 ``events?after=`` 的游标就会**跳过** durable 事件
    ——最坏情况是漏掉 ``final_answer``，用户永远看不到结果。

    断言方式：对**每一条** durable 事件，用它自己的 seq 当游标重连，
    都必须恰好拿到它之后的那些 durable 事件。
    """
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=_client_factory("结果"))
    task = await service.create_task("断线重连")
    await service.run_task(task.id)

    events = await _drain(service.get_queue(task.id))
    durable = [e for e in events if not is_streaming_event_type(EventType(e["type"]))]
    assert len(durable) >= 4  # 至少要覆盖 run_start/user/assistant/final_answer

    for index, event in enumerate(durable):
        resumed = await service.replay(task.id, after_seq=event["seq"])
        assert [e.id for e in resumed] == [e["id"] for e in durable[index + 1 :]], (
            f"用 seq={event['seq']}({event['type']}) 重连时拿到的不是它之后的 durable 事件"
        )

    # 最坏情况的具体表达：从 final_answer 的前一条重连，必须能拿到 final_answer。
    # 旧实现下这一步会跳过它——用户重连后永远看不到结果。
    full = await service.replay(task.id, after_seq=0)
    types = [e.type for e in full]
    assert "final_answer" in types
    final_index = types.index("final_answer")
    if final_index > 0:
        resumed = await service.replay(task.id, after_seq=full[final_index - 1].seq)
        assert "final_answer" in [e.type for e in resumed]

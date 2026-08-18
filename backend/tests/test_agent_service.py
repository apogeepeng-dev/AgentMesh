"""AgentService 桥接单测：mock 模型跑通 Task → Agent → 事件落库 + 推流。"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from app.dao.entities import TaskStatus
from app.dao.factory import InMemoryDAOFactory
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

    # durable 事件已持久化，seq 从 1 递增，可回放
    replayed = await service.replay(task.id, after_seq=0)
    assert len(replayed) == len(events)
    assert [e.seq for e in replayed] == list(range(1, len(events) + 1))

    # after_seq 过滤
    tail = await service.replay(task.id, after_seq=3)
    assert [e.seq for e in tail] == list(range(4, len(events) + 1))


async def test_run_task_error_marks_task_error() -> None:
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=lambda model: FailingClient())
    task = await service.create_task("会失败的任务")
    await service.run_task(task.id)

    await _drain(service.get_queue(task.id))

    stored = await dao.task_repository().get(task.id)
    assert stored is not None
    assert stored.status is TaskStatus.ERROR

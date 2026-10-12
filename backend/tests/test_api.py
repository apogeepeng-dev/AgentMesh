"""API + SSE 集成测试：创建任务 → 运行 → SSE 流 → 事件回放（httpx + ASGITransport）。"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.api.deps import get_agent_service, get_dao_factory
from app.dao.factory import InMemoryDAOFactory
from app.main import app
from app.runtime.event.bus import is_streaming_event_type
from app.runtime.event.events import EventType
from app.runtime.model.client import ModelClient
from app.services.agent_service import AgentService


class MockModelClient(ModelClient):
    """始终返回 finished 动作的 mock 模型。"""

    def __init__(self, answer: str) -> None:
        self._answer = answer

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"action_type": "finished", "answer": self._answer}
                        )
                    },
                    "finish_reason": "stop",
                }
            ]
        }


@pytest.fixture
async def api_client():
    """每个测试独立的内存 DAO + mock 服务，覆盖依赖注入。"""
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=lambda model: MockModelClient("端到端完成"))
    app.dependency_overrides[get_agent_service] = lambda: service
    app.dependency_overrides[get_dao_factory] = lambda: dao
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    app.dependency_overrides.clear()


async def test_create_and_get_task(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.post("/api/tasks", json={"goal": "测试目标"})
    assert resp.status_code == 201
    task_id = resp.json()["id"]

    resp = await api_client.get(f"/api/tasks/{task_id}")
    assert resp.status_code == 200
    assert resp.json()["goal"] == "测试目标"
    assert resp.json()["status"] == "pending"


async def test_run_stream_and_replay(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.post("/api/tasks", json={"goal": "跑一个任务"})
    task_id = resp.json()["id"]

    resp = await api_client.post(f"/api/tasks/{task_id}/run")
    assert resp.status_code == 202

    events: list[dict[str, Any]] = []
    async with api_client.stream("GET", f"/api/tasks/{task_id}/stream") as resp:
        assert resp.status_code == 200
        async for line in resp.aiter_lines():
            if line.startswith("data: "):
                payload = line[6:]
                if payload == "[DONE]":
                    break
                events.append(json.loads(payload))

    types = [e["type"] for e in events]
    assert "final_answer" in types
    assert "agent_run_end" in types

    final = next(e for e in events if e["type"] == "final_answer")
    assert final["data"]["content"] == "端到端完成"

    # 事件回放（断线重连）：SSE 流 = durable + streaming，
    # 而回放只有 durable——流式增量不落库（整段内容由 assistant_message 承载，
    # 逐字增量回放既没必要又会拖慢重连）。因此这里按"过滤掉流式类型后逐一对齐"断言。
    resp = await api_client.get(f"/api/tasks/{task_id}/events")
    assert resp.status_code == 200
    replayed = resp.json()
    assert [e["type"] for e in replayed] == [
        t for t in types if not is_streaming_event_type(EventType(t))
    ]
    assert [e["id"] for e in replayed] == [
        e["id"] for e in events if not is_streaming_event_type(EventType(e["type"]))
    ]

    # 任务状态最终 FINISHED
    resp = await api_client.get(f"/api/tasks/{task_id}")
    assert resp.json()["status"] == "finished"


async def test_sessions(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.post("/api/sessions", json={"title": "会话A"})
    assert resp.status_code == 201
    resp = await api_client.get("/api/sessions")
    assert resp.status_code == 200
    assert len(resp.json()) == 1

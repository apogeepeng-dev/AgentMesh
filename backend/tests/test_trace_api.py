"""Trace API 集成测试：创建任务→运行→查询结构化 Trace。"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.api.deps import get_agent_service, get_dao_factory
from app.dao.factory import InMemoryDAOFactory
from app.main import app
from app.runtime.model.client import ModelClient
from app.services.agent_service import AgentService


class UsageMockClient(ModelClient):
    """返回带 usage 的 finished 响应。"""

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps({"action_type": "finished", "answer": "ok"})
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        }


@pytest.fixture
async def api_client():
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=lambda model: UsageMockClient())
    app.dependency_overrides[get_agent_service] = lambda: service
    app.dependency_overrides[get_dao_factory] = lambda: dao
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    app.dependency_overrides.clear()


async def test_get_trace(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.post("/api/tasks", json={"goal": "测试", "model_id": "deepseek-chat"})
    task_id = resp.json()["id"]
    await api_client.post(f"/api/tasks/{task_id}/run")

    # 读 SSE 直到结束，保证事件已落库
    async with api_client.stream("GET", f"/api/tasks/{task_id}/stream") as resp:
        async for line in resp.aiter_lines():
            if line == "data: [DONE]":
                break

    resp = await api_client.get(f"/api/traces/{task_id}")
    assert resp.status_code == 200
    trace = resp.json()
    assert trace["task_id"] == task_id
    assert trace["event_count"] > 0
    assert trace["total_prompt_tokens"] == 100
    assert trace["total_completion_tokens"] == 50
    assert trace["latency_ms"] is not None

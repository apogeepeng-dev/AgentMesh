"""知识库 API + Agent 主链路接线测试。

两个关注点：
1. **接口**：入库 / 检索 / 状态 / 未启用时 503 / 输入错误 400。
2. **接线**：``AgentService`` 在知识库有内容时**真的**给 Agent 注册并调用了
   ``knowledge_search``——这是"RAG 接入主链路"与"只在 demo 里能跑"的分界线。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import httpx
import pytest

from app.api.deps import get_agent_service, get_dao_factory, get_knowledge_base_service
from app.dao.factory import InMemoryDAOFactory
from app.main import app
from app.rag.embedder import Embedder
from app.rag.knowledge_base import KnowledgeBase
from app.runtime.event.events import EventType
from app.runtime.model.client import ModelClient
from app.services.agent_service import AgentService

_VOCAB = ["报销", "差旅", "发票", "年假", "审批", "标准", "住宿"]

_TRAVEL = "差旅报销标准：一线城市住宿每晚不超过 600 元，报销时必须提供发票。"


class FakeEmbedder(Embedder):
    """词频向量（确定性，不加载 bge-m3）。"""

    async def embed(self, text: str) -> list[float]:
        return [float(text.count(word)) for word in _VOCAB] + [0.001]

    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        return [await self.embed(text) for text in texts]


def _kb() -> KnowledgeBase:
    from app.rag.vector_store import InMemoryVectorStore

    return KnowledgeBase(
        vector_store=InMemoryVectorStore(), embedder=FakeEmbedder(), reranker=None
    )


@pytest.fixture
async def kb_client():
    """知识库 API 客户端（注入真实 KnowledgeBase，但用假 embedder）。"""
    dao = InMemoryDAOFactory()
    kb = _kb()
    service = AgentService(
        dao, client_factory=lambda model: _NeverCalledClient(), knowledge_base=kb
    )
    app.dependency_overrides[get_agent_service] = lambda: service
    app.dependency_overrides[get_dao_factory] = lambda: dao
    app.dependency_overrides[get_knowledge_base_service] = lambda: kb
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c, kb
    app.dependency_overrides.clear()


class _NeverCalledClient(ModelClient):
    """API 测试不该真的调模型。"""

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
        raise AssertionError("本测试不应调用模型")

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        raise AssertionError("本测试不应调用模型")
        yield {}  # pragma: no cover


# ---------------- 接口 ----------------


async def test_add_document_returns_chunk_count(kb_client: Any) -> None:
    client, kb = kb_client

    resp = await client.post(
        "/api/knowledge/documents",
        json={"title": "差旅报销制度", "document_id": "travel", "text": _TRAVEL},
    )

    assert resp.status_code == 201
    body = resp.json()
    assert body["document_id"] == "travel"
    assert body["chunks"] >= 1
    assert kb.has_documents is True


async def test_add_document_without_content_returns_400(kb_client: Any) -> None:
    client, _kb_instance = kb_client
    resp = await client.post("/api/knowledge/documents", json={"title": "空的"})
    assert resp.status_code == 400


async def test_add_document_with_missing_file_returns_400(kb_client: Any) -> None:
    client, _kb_instance = kb_client
    resp = await client.post(
        "/api/knowledge/documents", json={"title": "缺失", "path": "no/such/file.pdf"}
    )
    assert resp.status_code == 400


async def test_search_returns_hits_with_provenance(kb_client: Any) -> None:
    client, _kb_instance = kb_client
    await client.post(
        "/api/knowledge/documents",
        json={"title": "差旅报销制度", "document_id": "travel", "text": _TRAVEL},
    )

    resp = await client.post("/api/knowledge/search", json={"query": "报销发票", "top_k": 1})

    assert resp.status_code == 200
    body = resp.json()
    assert body["query"] == "报销发票"
    assert body["reranked"] is False
    assert body["hits"], "应命中至少一块"
    hit = body["hits"][0]
    assert "发票" in hit["text"]
    assert hit["document_id"] == "travel"
    # 溯源字段即使没有章节，也应带出文档标题
    assert hit["doc_title"] == "差旅报销制度"
    assert isinstance(hit["section_path"], list)


async def test_search_rejects_bad_top_k(kb_client: Any) -> None:
    client, _kb_instance = kb_client
    resp = await client.post("/api/knowledge/search", json={"query": "x", "top_k": 0})
    assert resp.status_code == 400


async def test_stats_reports_index_state(kb_client: Any) -> None:
    client, _kb_instance = kb_client
    await client.post(
        "/api/knowledge/documents",
        json={"title": "差旅报销制度", "document_id": "travel", "text": _TRAVEL},
    )

    resp = await client.get("/api/knowledge/stats")

    assert resp.status_code == 200
    body = resp.json()
    assert body["documents"] == 1
    assert body["chunks"] >= 1
    assert body["sparse"] is True
    assert body["rerank"] is False
    assert body["embedder"]


async def test_endpoints_return_503_when_knowledge_disabled() -> None:
    """未启用时给"怎么启用"，而不是一个永远检索不到的假成功。"""
    app.dependency_overrides[get_knowledge_base_service] = lambda: None
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            for method, path, payload in [
                ("post", "/api/knowledge/documents", {"title": "x", "text": "y"}),
                ("post", "/api/knowledge/search", {"query": "x"}),
                ("get", "/api/knowledge/stats", None),
            ]:
                resp = (
                    await client.post(path, json=payload)
                    if method == "post"
                    else await client.get(path)
                )
                assert resp.status_code == 503, path
                assert "AGENTMESH_KNOWLEDGE" in resp.json()["detail"]
    finally:
        app.dependency_overrides.clear()


# ---------------- 接线：Agent 真的会调这个工具 ----------------


class ScriptedClient(ModelClient):
    """第一轮调 knowledge_search，第二轮给最终答案。"""

    supports_streaming = True

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.tool_result_seen = ""

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
        raise AssertionError("应走流式路径")

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        self.requests.append(request)
        if len(self.requests) == 1:
            yield {
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call-kb",
                                    "function": {
                                        "name": "knowledge_search",
                                        "arguments": json.dumps({"query": "报销发票"}),
                                    },
                                }
                            ]
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            }
            return
        # 第二轮：确认工具结果已经进了历史消息
        for message in request.get("messages") or []:
            if message.get("role") == "tool":
                self.tool_result_seen = str(message.get("content") or "")
        answer = json.dumps({"action_type": "finished", "answer": "住宿上限 600 元，需发票。"})
        yield {"choices": [{"index": 0, "delta": {"content": answer}}]}
        yield {"choices": [{"index": 0, "delta": {"content": ""}, "finish_reason": "stop"}]}


async def test_agent_registers_and_calls_knowledge_search() -> None:
    dao = InMemoryDAOFactory()
    kb = await _populated_kb()
    client = ScriptedClient()
    service = AgentService(dao, client_factory=lambda model: client, knowledge_base=kb)

    task = await service.create_task("差旅住宿标准是多少")
    await service.run_task(task.id)

    events = await _drain(service.get_queue(task.id))
    types = [e["type"] for e in events]

    # 真的发生了工具调用，而不是只把工具"注册"了
    calls = [e for e in events if e["type"] == "tool_call"]
    assert [c["data"]["name"] for c in calls] == ["knowledge_search"]
    assert "final_answer" in types

    # 工具结果里带原文与来源，且已回灌进第二轮模型请求
    results = [e for e in events if e["type"] == "tool_result"]
    assert "发票" in str(results[0]["data"]["result"])
    assert "《差旅报销制度》" in str(results[0]["data"]["result"])
    assert "发票" in client.tool_result_seen


async def test_agent_without_knowledge_does_not_register_tool() -> None:
    """未接知识库时行为与以前完全一致（不注册工具、不加检索指引）。"""
    service = AgentService(InMemoryDAOFactory(), client_factory=lambda model: ScriptedClient())

    from app.dao.entities import Task

    agent = service._build_agent(Task(goal="普通问题"))

    assert agent.tool_manager.get_tool_names() == []
    assert "knowledge_search" not in agent.instructions


async def test_agent_with_empty_knowledge_does_not_register_tool() -> None:
    """空库不注册：否则模型白跑一轮工具调用、只拿到"未找到"。"""
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda model: ScriptedClient(), knowledge_base=_kb()
    )

    from app.dao.entities import Task

    agent = service._build_agent(Task(goal="普通问题"))

    assert agent.tool_manager.get_tool_names() == []


async def test_agent_with_populated_knowledge_registers_tool_and_hint() -> None:
    kb = await _populated_kb()
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda model: ScriptedClient(), knowledge_base=kb
    )

    from app.dao.entities import Task

    agent = service._build_agent(Task(goal="普通问题"))

    assert agent.tool_manager.get_tool_names() == ["knowledge_search"]
    assert "knowledge_search" in agent.instructions


async def _populated_kb() -> KnowledgeBase:
    kb = _kb()
    await kb.add_document("travel", "差旅报销制度", text=_TRAVEL)
    return kb


async def _drain(queue: Any) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        item = await queue.get()
        if item is None:
            return events
        events.append(item)


def test_event_type_enum_has_tool_events() -> None:
    assert EventType.TOOL_CALL.value == "tool_call"
    assert EventType.TOOL_RESULT.value == "tool_result"

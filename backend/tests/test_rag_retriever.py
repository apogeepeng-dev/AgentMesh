"""RAG 检索 + knowledge_search 工具 + Agent 引用 集成测试。"""

from __future__ import annotations

import json
from typing import Any

from app.operators.noop import NoopOperator
from app.rag.embedder import Embedder
from app.rag.knowledge import build_knowledge_search_tool
from app.rag.retriever import Retriever
from app.rag.vector_store import InMemoryVectorStore
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.tool.registry import ToolManager


class CharCountEmbedder(Embedder):
    """字符计数向量（确定性，相似文本→相似向量）。"""

    async def embed(self, text: str) -> list[float]:
        vec = [0.0] * 128
        for ch in text.lower():
            vec[ord(ch) % 128] += 1.0
        return vec


class ScriptedClient(ModelClient):
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = responses

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return self._responses.pop(0)


def _tool_call_response() -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "knowledge_search",
                                "arguments": '{"query": "AgentMesh"}',
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ]
    }


async def test_retriever_add_and_search() -> None:
    retriever = Retriever(InMemoryVectorStore(), CharCountEmbedder())
    await retriever.add_document("d1", "cats are cute animals")
    await retriever.add_document("d2", "dogs bark loudly")

    results = await retriever.search("cats", top_k=1)

    assert results[0].chunk.document_id == "d1"


async def test_agent_uses_knowledge_search_tool() -> None:
    retriever = Retriever(InMemoryVectorStore(), CharCountEmbedder())
    await retriever.add_document("d1", "AgentMesh 是一个多模态多智能体平台")

    tool = build_knowledge_search_tool(retriever)
    client = ScriptedClient(
        [
            _tool_call_response(),
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "action_type": "finished",
                                    "answer": "AgentMesh 是多模态多智能体平台",
                                }
                            )
                        },
                        "finish_reason": "stop",
                    }
                ]
            },
        ]
    )
    agent = Agent(
        instructions="你是助手",
        model=AgentModel(id="mock", provider="mock"),
        client=client,
        tool_manager=ToolManager([tool]),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
    )

    answer = await agent.run("AgentMesh 是什么？")

    assert answer == "AgentMesh 是多模态多智能体平台"

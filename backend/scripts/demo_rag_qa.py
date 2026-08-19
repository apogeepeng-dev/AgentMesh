"""Demo 3a：知识库问答（RAG 检索 → Agent 引用）。"""

from __future__ import annotations

import asyncio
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


def _content(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}


async def main() -> None:
    print("=== Demo 3a：知识库问答（RAG）===")
    retriever = Retriever(InMemoryVectorStore(), CharCountEmbedder())
    await retriever.add_document(
        "doc1", "AgentMesh 是一个多模态多智能体平台，支持图像生成、RAG 检索、人工审批。"
    )
    print("[RAG] 文档已入库，切块 + 嵌入\n")

    tool = build_knowledge_search_tool(retriever)
    tool_call = {
        "id": "c1",
        "type": "function",
        "function": {"name": "knowledge_search", "arguments": '{"query": "AgentMesh"}'},
    }
    agent = Agent(
        instructions="你是知识库助手，回答前先检索知识库",
        model=AgentModel(id="mock", provider="mock"),
        client=ScriptedClient(
            [
                {
                    "choices": [
                        {
                            "message": {"content": None, "tool_calls": [tool_call]},
                            "finish_reason": "tool_calls",
                        }
                    ]
                },
                _content(
                    json.dumps(
                        {
                            "action_type": "finished",
                            "answer": "AgentMesh 是一个多模态多智能体平台",
                        }
                    )
                ),
            ]
        ),
        tool_manager=ToolManager([tool]),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
    )
    answer = await agent.run("AgentMesh 是什么？")
    print(f"[Agent] 回答: {answer}")
    print("\n=== Demo 3a 完成：文档入库 → 检索 → Agent 引用 ===")


if __name__ == "__main__":
    asyncio.run(main())

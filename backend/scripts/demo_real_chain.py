"""Demo：真实模型端到端链路（DeepSeek + RAG 工具调用）。

链路：真实 DeepSeek 模型 → 收到 knowledge_search 工具调用 → 执行检索 → 基于结果作答。
用一条模型不可能凭空知道的事实（总部城市）验证工具确实被调用。

运行：cd backend && .venv/Scripts/python -m scripts.demo_real_chain
要求：backend/.env 已配置 DEEPSEEK_API_KEY（真实调用会消耗少量额度）。
"""

from __future__ import annotations

import asyncio
import os

import app.core.config  # noqa: F401  副作用：加载 backend/.env 到 os.environ
from app.operators.noop import NoopOperator
from app.rag.embedder import Embedder
from app.rag.knowledge import build_knowledge_search_tool
from app.rag.retriever import Retriever
from app.rag.vector_store import InMemoryVectorStore
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import BaseEvent, EventType
from app.runtime.model.resolver import create_client, resolve_model
from app.runtime.tool.registry import ToolManager

# 模型无法凭空知道的事实，只有检索知识库才能答出 → 验证工具链路
_KNOWLEDGE = [
    "AgentMesh 成立于 2025 年，总部位于上海市浦东新区，核心产品是 AgentMesh Pro 智能体平台。",
    "AgentMesh Pro 支持多模态输入、RAG 知识库问答与人工审批（HITL）三种能力。",
    "AgentMesh 的使命是让每个团队都能搭建自己的多智能体应用。",
]

_INSTRUCTIONS = (
    "你是知识库问答助手。回答用户问题前，必须先调用 knowledge_search 工具检索知识库；"
    "拿到检索结果后，基于结果回答。结束时输出 JSON："
    '{"action_type": "finished", "answer": "你的回答"}'
)


class CharCountEmbedder(Embedder):
    """轻量确定性嵌入（演示用；生产可换成真实 embedding API）。"""

    def __init__(self, dim: int = 128) -> None:
        self._dim = dim

    async def embed(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        for ch in text.lower():
            vec[ord(ch) % self._dim] += 1.0
        return vec


def _fmt(event: BaseEvent) -> str:
    data = event.data
    match event.type:
        case EventType.USER_MESSAGE:
            return f"[用户] {data.get('content', '')}"
        case EventType.ASSISTANT_MESSAGE:
            usage = data.get("usage") or {}
            toks = usage.get("total_tokens")
            tc = data.get("tool_calls") or []
            parts = []
            if tc:
                parts.append(f"工具调用: {[c['name'] for c in tc]}")
            if data.get("content"):
                parts.append(str(data["content"])[:200])
            suffix = f"（tokens={toks}）" if toks else ""
            return f"[模型] {' '.join(parts)}{suffix}"
        case EventType.TOOL_CALL:
            return f"[工具→] {data.get('name')}({data.get('arguments')})"
        case EventType.TOOL_RESULT:
            return f"[工具←] {str(data.get('result'))[:200]}"
        case EventType.FINAL_ANSWER:
            return f"[最终回答] {data.get('content', '')}"
        case _:
            return f"[{event.type.value}]"


async def main() -> None:
    print("=== Demo：真实模型端到端链路（DeepSeek + RAG）===\n")
    key = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not key:
        print("错误：未找到 DEEPSEEK_API_KEY，请在 backend/.env 中配置。")
        return

    # 1. 知识库入库
    retriever = Retriever(InMemoryVectorStore(), CharCountEmbedder())
    for i, text in enumerate(_KNOWLEDGE, 1):
        await retriever.add_document(f"doc{i}", text)
    print(f"[RAG] 已入库 {len(_KNOWLEDGE)} 条文档\n")

    # 2. 真实模型客户端
    model = resolve_model("deepseek-chat")  # base_url=https://api.deepseek.com/v1
    client = create_client(model)
    tool = build_knowledge_search_tool(retriever)
    agent = Agent(
        instructions=_INSTRUCTIONS,
        model=model,
        client=client,
        tool_manager=ToolManager([tool]),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
    )

    # 3. 订阅事件流实时打印
    agent.event_stream.subscribe(lambda e: print(_fmt(e)))

    question = "AgentMesh 的总部设在哪里？"
    print(f"提问：{question}\n")
    answer = await agent.run(question)
    print("\n=== 链路完成 ===")
    print(f"最终回答：{answer}")

    if "上海" in answer:
        print("[OK] 模型通过检索获得了知识库事实，工具调用链路验证成功")
    else:
        print("[INFO] 回答未命中知识库事实，可重跑或调整 instructions（工具链路仍已执行）")


if __name__ == "__main__":
    asyncio.run(main())

"""把 Retriever 暴露为 Agent 可调用的 knowledge_search 工具（对应 §12）。"""

from __future__ import annotations

from app.rag.retriever import Retriever
from app.runtime.tool.base import Tool


def build_knowledge_search_tool(retriever: Retriever) -> Tool:
    """构建 knowledge_search 工具：查询知识库，返回相关分块文本。"""

    async def search(query: str, top_k: int = 3) -> str:
        results = await retriever.search(query, top_k=top_k)
        if not results:
            return "未找到相关内容"
        return "\n".join(f"- {r.chunk.text}" for r in results)

    return Tool(
        name="knowledge_search",
        description="检索知识库，返回与查询最相关的文档片段",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "top_k": {"type": "integer"},
            },
            "required": ["query"],
        },
        function=search,
    )

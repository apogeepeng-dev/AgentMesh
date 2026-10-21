"""把知识库暴露为 Agent 可调用的 ``knowledge_search`` 工具（对应 §12）。

工具输出**带溯源信息**（文档标题 › 章节 › 页码），这是从"能检索到"到"能给引用"的关键：
模型的最终答案要标注来源，就必须在工具返回里看到来源；只丢一段正文给它，
它只能编一个出处。格式对齐常见 RAG 做法（``[1] 来源（页）`` + 正文）。
"""

from __future__ import annotations

from typing import Any, Protocol

from app.rag.vector_store import ScoredChunk
from app.runtime.tool.base import Tool

#: 一次检索最多返回几块。模型有时会传很大的 top_k（如 50），
#: 既拖慢检索又把上下文塞满——由工具侧兜住上限。
MAX_TOP_K = 5
DEFAULT_TOP_K = 3


class SupportsSearch(Protocol):
    """检索器契约。

    ``Retriever`` 与 ``HybridRetriever`` 都满足（后者是混合检索 + 重排的那条链路），
    因此工具不需要知道背后是单路还是多路召回。
    """

    async def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]: ...


def _provenance(chunk: Any) -> str:
    """从 chunk 元数据里拼出「文档 › 章节（页）」；没有元数据就返回空串。"""
    metadata = getattr(chunk, "metadata", None) or {}
    title = str(metadata.get("doc_title") or "").strip()
    section_path = metadata.get("section_path") or []
    section = " › ".join(str(part) for part in section_path if part)

    page_start = metadata.get("page_start")
    page_end = metadata.get("page_end")
    if isinstance(page_start, int) and page_start > 0:
        pages = (
            f"p.{page_start}"
            if page_end in (None, page_start)
            else f"p.{page_start}-{page_end}"
        )
    else:
        pages = ""

    head = f"《{title}》" if title else ""
    if section:
        head = f"{head} › {section}" if head else section
    if pages:
        head = f"{head}（{pages}）" if head else pages
    return head


def format_hits(hits: list[ScoredChunk]) -> str:
    """把检索结果渲染成给模型看的文本（编号 + 来源 + 正文）。"""
    blocks: list[str] = []
    for index, hit in enumerate(hits, start=1):
        source = _provenance(hit.chunk)
        header = f"[{index}] {source}".rstrip()
        body = hit.chunk.text.strip()
        blocks.append(f"{header}\n{body}" if header else f"[{index}]\n{body}")
    return "\n\n".join(blocks)


def build_knowledge_search_tool(
    retriever: SupportsSearch, *, max_top_k: int = MAX_TOP_K
) -> Tool:
    """构建 ``knowledge_search`` 工具：检索知识库并返回带来源的片段。"""

    async def search(query: str, top_k: int = DEFAULT_TOP_K) -> str:
        try:
            requested = int(top_k)
        except (TypeError, ValueError):
            requested = DEFAULT_TOP_K
        k = max(1, min(requested, max_top_k))

        hits = await retriever.search(query, top_k=k)
        if not hits:
            return "未找到相关内容。可以换个说法再检索一次，或直接说明知识库中没有该信息。"
        return format_hits(hits)

    return Tool(
        name="knowledge_search",
        description=(
            "检索企业知识库，返回与查询最相关的文档片段。"
            "回答事实、数据、政策、流程类问题时应先调用本工具，"
            "并在答案中注明引用的文档与章节。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索关键词或问句"},
                "top_k": {
                    "type": "integer",
                    "description": f"返回片段数（1-{max_top_k}）",
                },
            },
            "required": ["query"],
        },
        function=search,
    )

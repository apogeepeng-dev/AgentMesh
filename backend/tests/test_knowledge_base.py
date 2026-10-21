"""知识库 + knowledge_search 工具单测（不加载 bge-m3，用确定性假 embedder）。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from app.rag.embedder import Embedder
from app.rag.knowledge import (
    DEFAULT_TOP_K,
    MAX_TOP_K,
    build_knowledge_search_tool,
    format_hits,
)
from app.rag.knowledge_base import KnowledgeBase, sentence_transformers_available
from app.rag.vector_store import Chunk, InMemoryVectorStore, ScoredChunk

# 固定词表：让"余弦相似度"在测试里有可解释的语义
_VOCAB = ["报销", "差旅", "发票", "年假", "审批", "标准", "住宿"]


class FakeEmbedder(Embedder):
    """按词频构造向量（确定性、无外部依赖）。"""

    async def embed(self, text: str) -> list[float]:
        # 末尾留一维极小值，避免零向量导致余弦除零
        return [float(text.count(word)) for word in _VOCAB] + [0.001]

    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        return [await self.embed(text) for text in texts]


def _kb(**kwargs: Any) -> KnowledgeBase:
    return KnowledgeBase(
        vector_store=InMemoryVectorStore(),
        embedder=FakeEmbedder(),
        reranker=None,  # 不加载 cross-encoder
        **kwargs,
    )


_TRAVEL = "差旅报销标准：一线城市住宿每晚不超过 600 元，报销时必须提供发票。"
_LEAVE = "年假规定：入职满一年享受 5 天年假，休假需提前审批。"


# ---------------- 入库 ----------------


async def test_add_document_chunks_and_reports_stats() -> None:
    kb = _kb()

    count = await kb.add_document("doc-travel", "差旅报销制度", text=_TRAVEL)

    assert count >= 1
    assert kb.has_documents is True
    stats = kb.stats()
    assert stats.documents == 1
    assert stats.chunks == count
    assert stats.sparse is True  # BM25 与稠密共用同一份 chunk
    assert stats.rerank is False


async def test_add_document_rejects_empty_content() -> None:
    kb = _kb()
    with pytest.raises(ValueError, match="内容为空"):
        await kb.add_document("d1", "空文档", text="   ")


async def test_add_document_reads_local_file(tmp_path: Any) -> None:
    kb = _kb()
    file = tmp_path / "policy.md"
    file.write_text(_TRAVEL, encoding="utf-8")

    count = await kb.add_document("doc-file", "制度文件", path=str(file))

    assert count >= 1
    hits = await kb.search("差旅报销发票", top_k=1)
    assert hits and "发票" in hits[0].chunk.text


async def test_add_document_missing_file_raises(tmp_path: Any) -> None:
    kb = _kb()
    with pytest.raises(ValueError, match="文件不存在"):
        await kb.add_document("d1", "缺失", path=str(tmp_path / "nope.pdf"))


async def test_empty_knowledge_base_reports_no_documents() -> None:
    kb = _kb()
    assert kb.has_documents is False
    assert kb.stats().chunks == 0
    assert await kb.search("随便问问") == []


# ---------------- 检索 ----------------


async def test_search_ranks_relevant_document_first() -> None:
    kb = _kb()
    await kb.add_document("doc-travel", "差旅报销制度", text=_TRAVEL)
    await kb.add_document("doc-leave", "年假规定", text=_LEAVE)

    hits = await kb.search("差旅报销需要提供什么票据", top_k=2)

    assert hits, "应至少命中一块"
    assert hits[0].chunk.document_id == "doc-travel"
    assert "发票" in hits[0].chunk.text


async def test_search_respects_top_k() -> None:
    kb = _kb()
    await kb.add_document("a", "制度A", text=_TRAVEL)
    await kb.add_document("b", "制度B", text=_LEAVE)

    hits = await kb.search("报销 年假 审批", top_k=1)

    assert len(hits) == 1


async def test_search_blank_query_returns_empty() -> None:
    kb = _kb()
    await kb.add_document("a", "制度", text=_TRAVEL)
    assert await kb.search("   ") == []


# ---------------- 工具格式化 ----------------


def _scored(metadata: dict[str, Any], text: str = "正文", score: float = 0.9) -> ScoredChunk:
    return ScoredChunk(
        chunk=Chunk(id="c1", text=text, document_id="d1", metadata=metadata), score=score
    )


def test_format_hits_includes_document_section_and_pages() -> None:
    """来源必须可见：模型要给引用，就得先看到引用。"""
    hits = [
        _scored(
            {
                "doc_title": "差旅报销制度",
                "section_path": ["第三章", "3.2 住宿标准"],
                "page_start": 12,
                "page_end": 13,
            }
        )
    ]

    rendered = format_hits(hits)

    assert "《差旅报销制度》" in rendered
    assert "第三章 › 3.2 住宿标准" in rendered
    assert "p.12-13" in rendered
    assert "正文" in rendered


def test_format_hits_single_page_shows_one_number() -> None:
    rendered = format_hits([_scored({"doc_title": "手册", "page_start": 7, "page_end": 7})])
    assert "p.7" in rendered
    assert "p.7-7" not in rendered


def test_format_hits_without_metadata_degrades_gracefully() -> None:
    rendered = format_hits([_scored({}, text="纯净正文")])
    assert "[1]" in rendered
    assert "纯净正文" in rendered
    assert "《" not in rendered


# ---------------- 工具契约 ----------------


def test_tool_exposes_expected_schema() -> None:
    tool = build_knowledge_search_tool(_kb().retriever)

    assert tool.name == "knowledge_search"
    assert tool.parameters["required"] == ["query"]
    assert "query" in tool.parameters["properties"]
    assert "top_k" in tool.parameters["properties"]
    assert "引用" in tool.description  # 提示模型标注来源


async def test_tool_caps_top_k_and_defaults() -> None:
    """模型可能传很大的 top_k：工具侧要兜住上限，而不是把上下文塞满。"""
    recorded: list[int] = []

    class SpyRetriever:
        async def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
            recorded.append(top_k)
            return []

    tool = build_knowledge_search_tool(SpyRetriever())
    await tool.function(query="x", top_k=999)
    await tool.function(query="x")
    await tool.function(query="x", top_k=0)
    await tool.function(query="x", top_k="not-a-number")

    assert recorded == [MAX_TOP_K, DEFAULT_TOP_K, 1, DEFAULT_TOP_K]


async def test_tool_reports_not_found_explicitly() -> None:
    class EmptyRetriever:
        async def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
            return []

    tool = build_knowledge_search_tool(EmptyRetriever())
    output = await tool.function(query="不存在的内容")

    # 明确告诉模型"没检索到"，避免它把空结果当成"没有约束"而自由发挥
    assert "未找到相关内容" in output


async def test_tool_returns_formatted_hits_from_real_kb() -> None:
    kb = _kb()
    await kb.add_document("doc-travel", "差旅报销制度", text=_TRAVEL)
    tool = build_knowledge_search_tool(kb.retriever)

    output = await tool.function(query="差旅报销发票", top_k=1)

    assert "《差旅报销制度》" in output
    assert "发票" in output


# ---------------- 依赖探测 ----------------


def test_sentence_transformers_probe_returns_bool() -> None:
    """只做 import 探测、不加载模型（2.2GB 权重不能出现在启动路径上）。"""
    assert isinstance(sentence_transformers_available(), bool)

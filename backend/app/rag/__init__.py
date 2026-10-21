"""RAG 管道（对应 PROJECT_PLAN §12）。

Document → Chunk → Embedding → 向量存储 → Retriever → Agent（作为 MCP 工具 knowledge_search）。
"""

from app.rag.embedder import Embedder
from app.rag.knowledge import build_knowledge_search_tool
from app.rag.knowledge_base import KnowledgeBase, resolve_knowledge_base
from app.rag.loader import load_text
from app.rag.retriever import Retriever
from app.rag.splitter import split_text
from app.rag.vector_store import Chunk, InMemoryVectorStore, ScoredChunk, VectorStore

__all__ = [
    "Chunk",
    "Embedder",
    "InMemoryVectorStore",
    "KnowledgeBase",
    "Retriever",
    "ScoredChunk",
    "VectorStore",
    "build_knowledge_search_tool",
    "load_text",
    "resolve_knowledge_base",
    "split_text",
]

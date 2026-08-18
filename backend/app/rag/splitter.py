"""文本分块（RAG splitter，对应 PROJECT_PLAN §12）。"""

from __future__ import annotations


def split_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    """把文本切成带重叠的块（重叠帮助保留跨块语义）。"""
    if chunk_size <= overlap:
        raise ValueError("chunk_size 必须大于 overlap")
    text = text.strip()
    if not text:
        return []

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
    return chunks

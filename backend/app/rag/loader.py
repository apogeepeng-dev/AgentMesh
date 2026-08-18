"""文档加载（RAG loader，对应 PROJECT_PLAN §12）。"""

from __future__ import annotations

from pathlib import Path


def load_text(path: str | Path) -> str:
    """读取文本文件内容（MVP 支持 txt/md 等纯文本；pdf/html 后置）。"""
    return Path(path).read_text(encoding="utf-8")

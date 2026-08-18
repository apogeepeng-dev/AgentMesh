"""Embedding 抽象（对应 PROJECT_PLAN §12）。"""

from __future__ import annotations

from abc import ABC, abstractmethod


class Embedder(ABC):
    """文本 → 向量。真实实现走 embedding API（OpenAI/本地模型），Phase 12 接。"""

    @abstractmethod
    async def embed(self, text: str) -> list[float]:
        """把文本编码成向量。"""

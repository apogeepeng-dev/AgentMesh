"""Embedding 抽象（对应 PROJECT_PLAN §12 / ITERATIONS 主题 1）。

**为什么必须有 `embed_batch`**：真实语料的 chunk 数在 500~1500 量级，
逐条调用 `embed()` 在 CPU 上会慢到不可用。批量接口的默认实现退化为逐条调用，
真实模型实现应覆写它做批推理。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence


class Embedder(ABC):
    """文本 → 向量。"""

    @abstractmethod
    async def embed(self, text: str) -> list[float]:
        """把文本编码成向量。"""

    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        """批量编码（默认逐条，真实模型应覆写为批推理）。"""
        return [await self.embed(text) for text in texts]

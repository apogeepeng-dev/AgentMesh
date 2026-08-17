"""模型客户端契约（对应 tarko `model-client.ts`）。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class ModelClient(ABC):
    """与具体供应商解耦，只暴露 OpenAI 兼容的 chat 接口。

    Phase 3 会基于此实现 ``OpenAICompatibleClient``（DeepSeek/Qwen/OpenAI 通用）。
    """

    @abstractmethod
    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        """发送一次 chat 请求，返回 OpenAI 兼容响应（choices/message）。"""

"""OpenAI 兼容模型客户端（对应 tarko `llm-client` / `chat.completions.create`）。

这是 ``ModelClient`` 的第一个真实实现：用 httpx 向任意 OpenAI 兼容端点发
POST /chat/completions。DeepSeek / Qwen / Moonshot / 智谱 GLM 均走同一协议，
因此换模型 = 换 base_url + model_id + api_key，本类无需改动。
"""

from __future__ import annotations

from typing import Any

import httpx

from app.runtime.model.client import ModelClient


class OpenAICompatibleClient(ModelClient):
    """OpenAI 兼容 chat 客户端。"""

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        # transport 用于测试注入 mock；生产走真实网络
        self._client = httpx.AsyncClient(transport=transport, timeout=timeout)

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        url = f"{self.base_url}/chat/completions"
        response = await self._client.post(url, json=request, headers=headers)
        response.raise_for_status()
        return response.json()

    async def close(self) -> None:
        await self._client.aclose()

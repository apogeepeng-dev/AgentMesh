"""OpenAI 兼容模型客户端（对应 tarko `llm-client` / `chat.completions.create`）。

这是 ``ModelClient`` 的第一个真实实现：用 httpx 向任意 OpenAI 兼容端点发
POST /chat/completions请求。DeepSeek / Qwen / Moonshot / 智谱 GLM 均走同一协议，
因此换模型 = 换 base_url + model_id + api_key，本类无需改动。

同时实现了 ``stream_chat``（真实 SSE）：逐行解析 ``data: {...}``，遇 ``data: [DONE]``
结束。Agent 主循环默认走流式，因此这两个方法里**流式才是主路径**。

产出chunk流
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.runtime.model.client import ModelClient


class OpenAICompatibleClient(ModelClient):
    """OpenAI 兼容 chat 客户端（非流式 + 流式）。"""

    supports_streaming = True

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        include_usage: bool = True,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        # 流式模式下 usage 只在最后一个 chunk 出现，且需要显式开启。
        # 若某供应商不接受 stream_options（400），构造时传 include_usage=False，
        # 代价是流式任务的 token/成本统计会归零。
        self.include_usage = include_usage  #token用量统计
        # transport 用于测试注入 mock；生产走真实网络
        self._client = httpx.AsyncClient(transport=transport, timeout=timeout)

    # 构造请求头
    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @property
    def _chat_url(self) -> str:
        return f"{self.base_url}/chat/completions"
    
    # 非流式，一次拿到全部响应
    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        """非流式请求（``stream=False``，即 OpenAI 默认）。"""
        response = await self._client.post(
            self._chat_url, json=request, headers=self._headers()
        )
        response.raise_for_status()
        return response.json()

    async def stream_chat(self, request: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        """真实 SSE 流式请求，逐个 yield 解析后的 chunk。

        实现要点：

        - ``stream_options.include_usage`` 默认开启，否则流式响应拿不到 token 数；
        - 出错时**先读完 body 再抛**，让异常带上上游的 error JSON——否则只有一行
          状态码，排查 400/401 时等于没有信息；
        - 非 ``data:`` 行（心跳、空行）与非法 JSON 行直接跳过，不打断流。
        """
        payload: dict[str, Any] = {**request, "stream": True}   # 在原始请求基础上加
        if self.include_usage:
            payload["stream_options"] = {"include_usage": True}


        # 发起流式请求  self._client.stream：httpx流式接口
        async with self._client.stream(
            "POST", self._chat_url, json=payload, headers=self._headers()
        ) as response:
            if response.status_code >= 400:
                # 先读完 body 再抛，并把它拼进异常消息。
                # httpx 的 raise_for_status() 不带响应体，只有一行状态码 +
                # "For more information check" 链接——排查 400/401 等于没有信息。
                body = (await response.aread()).decode("utf-8", errors="replace")
                raise httpx.HTTPStatusError(
                    f"模型端点返回 HTTP {response.status_code}: {body[:500]}",
                    request=response.request,
                    response=response,
                )
            # 逐行解析 SSE
            async for line in response.aiter_lines():
                line = line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data = line[len("data:") :].strip()
                if data == "[DONE]":
                    return
                try:
                    yield json.loads(data)
                except json.JSONDecodeError:
                    continue
    # 关闭底层的 httpx.AsyncClient，释放连接池资源。通常在应用关闭时调用
    async def close(self) -> None:
        await self._client.aclose()
"""
SSE 是一种基于纯文本的流式协议
: keep-alive

data: {"choices":[{"delta":{"content":"你"}}]}

data: {"choices":[{"delta":{"content":"好"}}]}

data: [DONE]

1 以 data: 开头：这是 SSE 规定的字段名。只有 data: 后面的内容才是有效数据。
2 空行分隔：SSE 规定，一个事件（event）由一个或多个字段行组成，以空行结束。
3 可能包含其他字段：除了 data:，SSE 还允许 event:、id:、retry: 等字段。
4 注释/心跳：以 : 开头的行是注释（比如 : keep-alive），通常用来保持连接不断开。
5 结束标志：OpenAI 协议在最后发送 data: [DONE] 表示流结束（这不是 SSE 标准，是 OpenAI 的约定）。
"""

"""模型客户端契约（对应 tarko `model-client.ts` / `llm-client.ts`）。

两类接口：

- ``chat``：一次性拿完整响应（非流式）。
- ``stream_chat``：拿 **chunk 序列**（流式，OpenAI SSE 原样 chunk）。

``stream_chat`` 有默认实现：退化为 ``chat``，再把完整响应**适配成一个 chunk**
（``message`` → ``delta``）。这样带来两个好处：

1. Agent 只需要一条代码路径——不支持流式的后端、以及全部测试替身，都能走同一条
   流式解析链路，不需要在 Agent 里写 ``if streaming`` 分支；
2. 单元测试天然覆盖流式解析（因为 mock 客户端也走 ``stream_chat``）。

是否**真流式**由 ``supports_streaming`` 声明，供上层标注 TTFT 的口径：
非真流式时"首字延迟"实际等于整段响应耗时，不能当首字延迟报出去。
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any


def _arguments_as_text(raw: Any) -> str:
    """把 tool call 的 arguments 统一成 JSON 字符串。

    流式协议里 ``arguments`` 是**分片字符串**（客户端逐片拼接后再解析），
    非流式响应里它通常已经是字符串，但也可能是对象——这里统一成字符串，
    保证适配后的 chunk 与真实分片同构。
    """
    if isinstance(raw, str):
        return raw
    if raw is None:
        return ""
    return json.dumps(raw, ensure_ascii=False)


def non_streaming_to_chunk(response: dict[str, Any]) -> dict[str, Any]:
    """把非流式响应适配成一个「流式 chunk」（``message`` → ``delta``）。

    必须与真实分片同构，否则 :meth:`ToolCallEngine.process_stream_chunk` 解析不了：

    - 顶层是 ``choices[0].delta`` 而不是 ``choices[0].message``；
    - native function calling 的分片按 ``index`` 归位，所以要补 ``index``；
    - ``arguments`` 必须是分片字符串（引擎把它们拼进缓冲区，结束时才 JSON 解析）；
    - usage 挂在 chunk 顶层（真实流式只在最后一个 chunk 带 usage）。
    """
    choices = response.get("choices") or [{}]
    choice = choices[0] if choices else {}
    message = choice.get("message") or {}

    delta: dict[str, Any] = {}
    if message.get("content") is not None:
        delta["content"] = message["content"]
    if message.get("reasoning_content"):
        delta["reasoning_content"] = message["reasoning_content"]

    tool_calls = message.get("tool_calls") or []
    if tool_calls:
        delta["tool_calls"] = [
            {
                "index": index,
                "id": call.get("id", ""),
                "type": call.get("type", "function"),
                "function": {
                    "name": (call.get("function") or {}).get("name", ""),
                    "arguments": _arguments_as_text(
                        (call.get("function") or {}).get("arguments")
                    ),
                },
            }
            for index, call in enumerate(tool_calls)
        ]

    chunk: dict[str, Any] = {
        "choices": [
            {"index": 0, "delta": delta, "finish_reason": choice.get("finish_reason")}
        ]
    }
    if response.get("usage"):
        chunk["usage"] = response["usage"]
    return chunk


class ModelClient(ABC):
    """与具体供应商解耦，只暴露 OpenAI 兼容的 chat 接口。"""

    #: 是否为真实 SSE 流式实现。默认 False —— 表示 ``stream_chat`` 是
    #: 「一次性请求 + 适配成单个 chunk」的退化实现，此时 TTFT 不是真实首字延迟。
    supports_streaming: bool = False

    @abstractmethod
    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        """发送一次非流式 chat 请求，返回 OpenAI 兼容响应（choices/message）。"""

    async def stream_chat(self, request: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        """发送一次流式请求，逐个 yield OpenAI 兼容的 chunk。

        默认实现退化为非流式请求 + 适配成单个 chunk（见
        :func:`non_streaming_to_chunk`）。真实实现请覆写本方法并置
        ``supports_streaming = True``。
        """
        yield non_streaming_to_chunk(await self.chat(request))

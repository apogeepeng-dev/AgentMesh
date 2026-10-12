"""流式模型客户端单测：SSE 解析 + 非流式响应的 chunk 适配。

全部用 ``httpx.MockTransport`` 注入假响应，不碰真实网络。
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.runtime.model.client import ModelClient, non_streaming_to_chunk
from app.runtime.model.openai import OpenAICompatibleClient

_BASE_URL = "https://example.invalid/v1"


def _sse(*payloads: dict[str, Any] | str) -> str:
    """把若干 payload 拼成 SSE 文本（含 [DONE]）。"""
    lines: list[str] = []
    for payload in payloads:
        body = payload if isinstance(payload, str) else json.dumps(payload)
        lines.append(f"data: {body}\n\n")
    lines.append("data: [DONE]\n\n")
    return "".join(lines)


def _chunk(content: str | None = None, finish_reason: str | None = None) -> dict[str, Any]:
    delta: dict[str, Any] = {}
    if content is not None:
        delta["content"] = content
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}]}


async def _collect(client: ModelClient, request: dict[str, Any]) -> list[dict[str, Any]]:
    return [chunk async for chunk in client.stream_chat(request)]


# ---------------- SSE 解析 ----------------


async def test_stream_chat_parses_sse_and_stops_at_done() -> None:
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        # [DONE] 之后仍塞一个 chunk，验证解析器确实在 [DONE] 处停下
        body = _sse(_chunk("你"), _chunk("好"), _chunk(finish_reason="stop"))
        body += f"data: {json.dumps(_chunk('不应出现'))}\n\n"
        return httpx.Response(200, text=body)

    client = OpenAICompatibleClient(_BASE_URL, api_key="k", transport=httpx.MockTransport(handler))
    chunks = await _collect(client, {"model": "m", "messages": []})

    assert [c["choices"][0]["delta"].get("content") for c in chunks] == ["你", "好", None]
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    # 请求确实开了流式，并要求带上 usage（否则流式下拿不到 token 数）
    assert captured[0]["stream"] is True
    assert captured[0]["stream_options"] == {"include_usage": True}
    await client.close()


async def test_stream_chat_include_usage_can_be_disabled() -> None:
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(200, text=_sse(_chunk("x")))

    client = OpenAICompatibleClient(
        _BASE_URL, transport=httpx.MockTransport(handler), include_usage=False
    )
    await _collect(client, {"model": "m", "messages": []})

    # 某些供应商不接受 stream_options，关掉后不能出现在请求里
    assert "stream_options" not in captured[0]
    await client.close()


async def test_stream_chat_skips_blank_and_malformed_lines() -> None:
    body = (
        "\n"
        ": keep-alive\n"  # SSE 注释/心跳
        'data: {"choices":[{"index":0,"delta":{"content":"ok"}}]}\n\n'
        "data: {不是合法 JSON}\n\n"
        "data: [DONE]\n\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=body)

    client = OpenAICompatibleClient(_BASE_URL, transport=httpx.MockTransport(handler))
    chunks = await _collect(client, {"model": "m", "messages": []})

    assert len(chunks) == 1
    assert chunks[0]["choices"][0]["delta"]["content"] == "ok"
    await client.close()


async def test_stream_chat_error_includes_upstream_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "model not found"}})

    client = OpenAICompatibleClient(_BASE_URL, transport=httpx.MockTransport(handler))
    with pytest.raises(httpx.HTTPStatusError) as excinfo:
        await _collect(client, {"model": "m", "messages": []})

    # 关键：报错要带上上游的 error JSON，否则只有一行状态码，排查 400 等于没信息
    assert "model not found" in str(excinfo.value)
    await client.close()


async def test_stream_chat_propagates_usage_from_last_chunk() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text=_sse(
                _chunk("hi"),
                {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}},
            ),
        )

    client = OpenAICompatibleClient(_BASE_URL, transport=httpx.MockTransport(handler))
    chunks = await _collect(client, {"model": "m", "messages": []})

    assert chunks[-1]["usage"]["prompt_tokens"] == 7
    await client.close()


async def test_chat_still_works_non_streaming() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert "stream" not in body  # 非流式不带 stream 字段
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "done"}, "finish_reason": "stop"}]}
        )

    client = OpenAICompatibleClient(_BASE_URL, transport=httpx.MockTransport(handler))
    response = await client.chat({"model": "m", "messages": []})

    assert response["choices"][0]["message"]["content"] == "done"
    await client.close()


def test_http_client_declares_streaming_support() -> None:
    # TTFT 的口径依赖这个声明：真流式才敢把它当首字延迟报
    assert OpenAICompatibleClient.supports_streaming is True
    assert ModelClient.supports_streaming is False


# ---------------- 非流式 → 单 chunk 适配 ----------------


def test_non_streaming_to_chunk_converts_message_to_delta() -> None:
    chunk = non_streaming_to_chunk(
        {
            "choices": [
                {
                    "message": {"content": "hello", "reasoning_content": "因为"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 1},
        }
    )

    choice = chunk["choices"][0]
    assert "message" not in choice
    assert choice["delta"]["content"] == "hello"
    assert choice["delta"]["reasoning_content"] == "因为"
    assert choice["finish_reason"] == "stop"
    assert chunk["usage"] == {"prompt_tokens": 1}


def test_non_streaming_to_chunk_makes_arguments_a_string_with_index() -> None:
    """native 分片协议要求 arguments 是字符串、且按下标归位。"""
    chunk = non_streaming_to_chunk(
        {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "echo", "arguments": {"text": "hi"}},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }
    )

    call = chunk["choices"][0]["delta"]["tool_calls"][0]
    assert call["index"] == 0
    assert call["id"] == "call_1"
    assert call["function"]["name"] == "echo"
    # 必须是字符串，引擎会把它拼进缓冲区、结束时才 json.loads
    assert json.loads(call["function"]["arguments"]) == {"text": "hi"}


async def test_default_stream_chat_delegates_to_chat() -> None:
    """只实现 chat 的客户端（含测试替身）也能走流式链路：退化成单个 chunk。"""

    class ChatOnly(ModelClient):
        async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
            return {"choices": [{"message": {"content": "only"}, "finish_reason": "stop"}]}

    client = ChatOnly()
    chunks = [c async for c in client.stream_chat({"model": "m", "messages": []})]

    assert len(chunks) == 1
    assert chunks[0]["choices"][0]["delta"]["content"] == "only"
    assert chunks[0]["choices"][0]["finish_reason"] == "stop"

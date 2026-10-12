"""HTTPImageProvider 单测（注入 httpx mock transport，不依赖网络）。"""

from __future__ import annotations

import base64

import httpx
import pytest

from app.operators.http_image_provider import HTTPImageProvider

_FAKE_JPEG = b"\xff\xd8\xff\xe0fakejpegbytes" * 4


def _mock_transport(handler: httpx.Request) -> httpx.Response:
    return httpx.Response(200, content=_FAKE_JPEG)


async def test_pollinations_generates_bytes() -> None:
    provider = HTTPImageProvider(
        backend="pollinations", transport=httpx.MockTransport(_mock_transport)
    )
    try:
        data = await provider.generate("a red apple")
        assert data == _FAKE_JPEG
    finally:
        await provider.close()


async def test_pollinations_encodes_prompt_and_size() -> None:
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, content=_FAKE_JPEG)

    provider = HTTPImageProvider(
        backend="pollinations", size="512x384", transport=httpx.MockTransport(handler)
    )
    try:
        await provider.generate("赛博朋克猫")
    finally:
        await provider.close()
    assert "width=512" in captured["url"]
    assert "height=384" in captured["url"]
    assert "nologo=true" in captured["url"]
    assert "%E8%B5%9B%E5%8D%9A" in captured["url"]  # 中文 prompt 已 URL 编码


async def test_openai_compatible_b64_json() -> None:
    payload = {"data": [{"b64_json": base64.b64encode(_FAKE_JPEG).decode()}]}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    provider = HTTPImageProvider(
        backend="openai_compatible",
        base_url="https://example.com/v1",
        api_key="sk-test",
        model="wanx-v1",
        transport=httpx.MockTransport(handler),
    )
    try:
        data = await provider.generate("a cat")
        assert data == _FAKE_JPEG
    finally:
        await provider.close()


async def test_openai_compatible_requires_key() -> None:
    provider = HTTPImageProvider(
        backend="openai_compatible",
        base_url="https://example.com/v1",
        transport=httpx.MockTransport(lambda r: httpx.Response(200)),
    )
    try:
        with pytest.raises(ValueError, match="API_KEY"):
            await provider.generate("a cat")
    finally:
        await provider.close()


async def test_openai_compatible_url_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/images/generations"):
            return httpx.Response(200, json={"data": [{"url": "https://cdn.example.com/img"}]})
        return httpx.Response(200, content=_FAKE_JPEG)

    provider = HTTPImageProvider(
        backend="openai_compatible",
        base_url="https://example.com/v1",
        api_key="sk-test",
        transport=httpx.MockTransport(handler),
    )
    try:
        data = await provider.generate("a cat")
        assert data == _FAKE_JPEG
    finally:
        await provider.close()

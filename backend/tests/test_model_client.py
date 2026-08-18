"""模型客户端 + 解析器单测：mock HTTP 验证请求/响应，resolver 验证 base_url/api_key 解析。"""

from __future__ import annotations

import json

import httpx
import pytest

from app.runtime.model.base import AgentModel
from app.runtime.model.openai import OpenAICompatibleClient
from app.runtime.model.resolver import create_client, resolve_model


def _handler(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-key"
    payload = json.loads(request.content)
    assert payload["model"] == "deepseek-chat"
    return httpx.Response(200, json={"choices": [{"message": {"content": "pong"}}]})


async def test_openai_compatible_client_chat() -> None:
    client = OpenAICompatibleClient(
        base_url="https://api.deepseek.com/v1/",
        api_key="test-key",
        transport=httpx.MockTransport(_handler),
    )
    resp = await client.chat(
        {"model": "deepseek-chat", "messages": [{"role": "user", "content": "ping"}]}
    )
    assert resp["choices"][0]["message"]["content"] == "pong"
    await client.close()


async def test_client_without_api_key_omits_auth_header() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers
        return httpx.Response(200, json={})

    client = OpenAICompatibleClient(
        base_url="http://localhost:8000/v1", transport=httpx.MockTransport(handler)
    )
    await client.chat({"model": "x", "messages": []})
    await client.close()


def test_resolve_model_by_provider() -> None:
    model = resolve_model("gpt-4o", provider="openai")
    assert model.provider == "openai"
    assert model.base_url == "https://api.openai.com/v1"


def test_resolve_model_by_search() -> None:
    model = resolve_model("deepseek-chat")
    assert model.provider == "deepseek"
    assert model.base_url == "https://api.deepseek.com/v1"


def test_resolve_model_reads_api_key_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-env-key")
    model = resolve_model("deepseek-chat")
    assert model.api_key == "sk-env-key"


def test_resolve_model_unknown_raises() -> None:
    with pytest.raises(ValueError, match="未知模型"):
        resolve_model("no-such-model")


def test_create_client_requires_base_url() -> None:
    with pytest.raises(ValueError, match="base_url"):
        create_client(AgentModel(id="x", provider="y"))


def test_create_client_returns_openai_client() -> None:
    model = resolve_model("deepseek-chat")
    client = create_client(model)
    assert isinstance(client, OpenAICompatibleClient)

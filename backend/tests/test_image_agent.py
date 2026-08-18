"""Image Agent 单测：模型输出 generate_image 动作 → 生成图片。"""

from __future__ import annotations

import json
from typing import Any

from app.agents.image import build_image_agent
from app.operators.image_provider import ImageProvider
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient


class MockImageProvider(ImageProvider):
    def __init__(self, image_bytes: bytes) -> None:
        self._image_bytes = image_bytes
        self.prompts: list[str] = []

    async def generate(self, prompt: str) -> bytes:
        self.prompts.append(prompt)
        return self._image_bytes


class ScriptedClient(ModelClient):
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = responses

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        if not self._responses:
            raise RuntimeError("no more responses")
        return self._responses.pop(0)


def _content(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}


async def test_image_agent_generates_image() -> None:
    provider = MockImageProvider(b"\x89PNG\r\n\x1a\n")
    client = ScriptedClient(
        [
            _content(json.dumps({"action_type": "generate_image", "inputs": {"prompt": "一只猫"}})),
            _content(json.dumps({"action_type": "finished", "answer": "已生成"})),
        ]
    )
    agent = build_image_agent(AgentModel(id="mock", provider="mock"), client, provider)

    answer = await agent.run("画一只猫")

    assert answer == "已生成"
    assert provider.prompts == ["一只猫"]

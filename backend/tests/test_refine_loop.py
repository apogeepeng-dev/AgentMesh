"""refine 循环集成测试：生成图 → Critic 评分 → 自动 refine（带上限）。"""

from __future__ import annotations

import json
from typing import Any

from app.agents.critic import CriticResult, build_critic_agent, parse_critic_result
from app.agents.image import build_image_agent
from app.operators.image_provider import ImageProvider
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient

_MODEL = AgentModel(id="mock", provider="mock")


class MockImageProvider(ImageProvider):
    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def generate(self, prompt: str) -> bytes:
        self.prompts.append(prompt)
        return b"\x89PNG\r\n\x1a\n"


class ScriptedClient(ModelClient):
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = responses

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return self._responses.pop(0)


class SingleResponseClient(ModelClient):
    def __init__(self, content: str) -> None:
        self._content = content

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return {"choices": [{"message": {"content": self._content}, "finish_reason": "stop"}]}


def _content(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}


def _image_client() -> ModelClient:
    """每次都输出 generate_image 动作 + finished 的模型。"""
    return ScriptedClient(
        [
            _content(json.dumps({"action_type": "generate_image", "inputs": {"prompt": "一只猫"}})),
            _content(json.dumps({"action_type": "finished", "answer": "已生成"})),
        ]
    )


async def _generate(provider: MockImageProvider) -> bytes:
    agent = build_image_agent(_MODEL, _image_client(), provider)
    await agent.run("画一只猫")
    return agent.operator.generated_image  # type: ignore[attr-defined]


async def _evaluate(image: bytes, verdict: dict[str, Any]) -> CriticResult:
    client = SingleResponseClient(
        json.dumps({"action_type": "finished", "answer": json.dumps(verdict)})
    )
    agent = build_critic_agent(_MODEL, client, image)
    answer = await agent.run("评估")
    return parse_critic_result(answer)


async def test_refine_loop_passes_after_one_refine() -> None:
    provider = MockImageProvider()
    verdicts = [
        {"passed": False, "score": 0.3, "suggestions": "颜色太暗"},
        {"passed": True, "score": 0.9, "suggestions": ""},
    ]
    max_refine = 2

    refine = 0
    passed = False
    while not passed and refine <= max_refine:
        image = await _generate(provider)
        verdict = verdicts[min(refine, len(verdicts) - 1)]
        result = await _evaluate(image, verdict)
        passed = result.passed
        if not passed:
            refine += 1

    assert passed is True
    assert refine == 1
    assert len(provider.prompts) == 2  # 生成了两次


async def test_refine_loop_respects_cap() -> None:
    provider = MockImageProvider()
    max_refine = 2

    refine = 0
    passed = False
    while not passed and refine <= max_refine:
        image = await _generate(provider)
        result = await _evaluate(image, {"passed": False, "score": 0.1, "suggestions": "不行"})
        passed = result.passed
        if not passed:
            refine += 1

    assert passed is False
    assert refine == max_refine + 1  # 循环跑了 max_refine+1 次后终止
    assert len(provider.prompts) == max_refine + 1

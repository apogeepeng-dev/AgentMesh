"""Demo 1：图像生成自检（生成 → Critic 评分 → refine → 通过）。"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from app.agents.critic import build_critic_agent, parse_critic_result
from app.agents.image import build_image_agent
from app.operators.image_provider import ImageProvider
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient

_MODEL = AgentModel(id="mock", provider="mock")


class MockImageProvider(ImageProvider):
    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, prompt: str) -> bytes:
        self.calls += 1
        print(f"    [ImageProvider] 生成 #{self.calls}: {prompt}")
        return b"\x89PNG\r\n\x1a\n"


class ScriptedClient(ModelClient):
    def __init__(self, contents: list[str]) -> None:
        self._contents = contents

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return {
            "choices": [
                {"message": {"content": self._contents.pop(0)}, "finish_reason": "stop"}
            ]
        }


def _finished(answer: str) -> str:
    return json.dumps({"action_type": "finished", "answer": answer})


async def generate(provider: MockImageProvider, prompt: str) -> bytes:
    agent = build_image_agent(
        _MODEL,
        ScriptedClient(
            [
                json.dumps({"action_type": "generate_image", "inputs": {"prompt": prompt}}),
                _finished("已生成"),
            ]
        ),
        provider,
    )
    await agent.run(prompt)
    return agent.operator.generated_image


async def main() -> None:
    print("=== Demo 1：图像生成自检 ===")
    provider = MockImageProvider()

    image = await generate(provider, "赛博朋克猫")

    verdicts = [
        {"passed": False, "score": 0.42, "suggestions": "颜色太暗"},
        {"passed": True, "score": 0.91, "suggestions": ""},
    ]
    for i, verdict in enumerate(verdicts, 1):
        critic = build_critic_agent(
            _MODEL, ScriptedClient([_finished(json.dumps(verdict))]), image
        )
        result = parse_critic_result(await critic.run("评估图片"))
        print(f"[Critic] 第 {i} 次评分: score={result.score} passed={result.passed}")
        if not result.passed:
            print(f"[Refine] 按建议「{result.suggestions}」重新生成…")
            image = await generate(provider, "更亮的赛博朋克猫")
    print("\n=== Demo 1 完成：图片通过 Critic 自检 ===")


if __name__ == "__main__":
    asyncio.run(main())

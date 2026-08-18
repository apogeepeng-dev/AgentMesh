"""Critic Agent 单测：VLM 评分 → 结构化 CriticResult。"""

from __future__ import annotations

import json
from typing import Any

from app.agents.critic import build_critic_agent, parse_critic_result
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient


class SingleResponseClient(ModelClient):
    def __init__(self, content: str) -> None:
        self._content = content

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        return {"choices": [{"message": {"content": self._content}, "finish_reason": "stop"}]}


async def test_critic_agent_scores_image() -> None:
    verdict = {"passed": False, "score": 0.4, "suggestions": "颜色太暗"}
    client = SingleResponseClient(
        json.dumps({"action_type": "finished", "answer": json.dumps(verdict)})
    )
    agent = build_critic_agent(AgentModel(id="qwen-vl-max", provider="qwen"), client, b"\x89PNG")

    answer = await agent.run("这张图合格吗？")
    result = parse_critic_result(answer)

    assert result.passed is False
    assert result.score == 0.4
    assert result.suggestions == "颜色太暗"


def test_parse_critic_result_unparseable() -> None:
    result = parse_critic_result("不是 JSON")
    assert result.passed is False
    assert result.score == 0.0


def test_parse_critic_result_pass() -> None:
    result = parse_critic_result(json.dumps({"passed": True, "score": 0.9}))
    assert result.passed is True
    assert result.score == 0.9

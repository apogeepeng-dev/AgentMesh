"""Vision Agent 集成测试：图片输入 → VLM 输出（DoD）。"""

from __future__ import annotations

import json
from typing import Any

from app.agents.vision import build_vision_agent
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient


class CapturingVLMModel(ModelClient):
    """记录请求消息并返回固定答案的 mock VLM。"""

    def __init__(self, answer: str) -> None:
        self._answer = answer
        self.last_messages: list[dict[str, Any]] = []

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.last_messages = request["messages"]
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"action_type": "finished", "answer": self._answer}
                        )
                    },
                    "finish_reason": "stop",
                }
            ]
        }


async def test_vision_agent_image_in_vlm_out() -> None:
    client = CapturingVLMModel("图里写着 AgentMesh")
    model = AgentModel(id="qwen-vl-max", provider="qwen")
    agent = build_vision_agent(model, client, image_bytes=b"\x89PNG\r\n\x1a\n")

    answer = await agent.run("这张图里有什么文字？")

    assert answer == "图里写着 AgentMesh"

    # mock VLM 收到的消息里应包含 image content（证明图片真的进了模型）
    assert any(
        isinstance(m.get("content"), list)
        and any(p.get("type") == "image_url" for p in m["content"])
        for m in client.last_messages
    )

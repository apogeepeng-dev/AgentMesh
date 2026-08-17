"""动作解析器（把模型文本输出解析为 Action）。"""

from __future__ import annotations

import json

from app.runtime.operator.base import Action


def parse_action(content: str) -> Action:
    """把模型输出解析为 Action。

    约定：模型输出 JSON，形如
      {"action_type": "click", "inputs": {...}, "thought": "..."}
    或
      {"action_type": "finished", "answer": "..."}
    若非 JSON（纯文本），视为 finished，answer 为整段文本。
    """
    content = content.strip()
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return Action(type="finished", inputs={"answer": content})
    if not isinstance(data, dict) or "action_type" not in data:
        return Action(type="finished", inputs={"answer": content})
    if data["action_type"] == "finished":
        return Action(type="finished", inputs={"answer": data.get("answer", "")})
    return Action(
        type=data["action_type"],
        inputs=data.get("inputs", {}),
        thought=data.get("thought", ""),
    )

"""动作解析器（把模型文本输出解析为 Action）。

**为什么需要容忍"JSON 夹在正文里"**（H 迭代修的）：
实测模型经常这样回：

    {"action_type": "generate_image", "inputs": {"prompt": "..."}}
    这就是你要的赛博朋克猫，图片生成中…

严格的 ``json.loads(整段文本)`` 会失败，于是整段被当成"纯文本回答"→ 判为 finished
→ **动作根本没执行**（图没生成，用户还看到一坨 JSON）。这在真实评测里被抓到：
`img-1` 用例"通过"了，但一张图都没有。

修法：先按整段严格解析（最快、最常见）；失败则扫描文本里每个 ``{``，用
``JSONDecoder.raw_decode`` 尝试解析出一个含 ``action_type`` 的对象。
这样"JSON + 解释文字"两种顺序都能正确取到动作。
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.runtime.operator.base import Action

_OBJECT_START = re.compile(r"\{")


def _to_action(data: dict[str, Any]) -> Action:
    if data.get("action_type") == "finished":
        return Action(type="finished", inputs={"answer": data.get("answer", "")})
    return Action(
        type=str(data["action_type"]),
        inputs=data.get("inputs", {}) or {},
        thought=str(data.get("thought", "") or ""),
    )


def _extract_embedded(content: str) -> dict[str, Any] | None:
    """从"JSON + 其他文字"里抽出第一个含 action_type 的对象。"""
    decoder = json.JSONDecoder()
    for match in _OBJECT_START.finditer(content):
        try:
            data, _ = decoder.raw_decode(content[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and "action_type" in data:
            return data
    return None


def parse_action(content: str) -> Action:
    """把模型输出解析为 Action。

    约定：模型输出 JSON，形如
      {"action_type": "click", "inputs": {...}, "thought": "..."}
    或
      {"action_type": "finished", "answer": "..."}
    若非 JSON（纯文本），视为 finished，answer 为整段文本。
    JSON 混在正文里时也能取出（见模块 docstring）。
    """
    text = (content or "").strip()
    if not text:
        return Action(type="finished", inputs={"answer": ""})

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        embedded = _extract_embedded(text)
        if embedded is None:
            return Action(type="finished", inputs={"answer": text})
        return _to_action(embedded)

    if not isinstance(data, dict) or "action_type" not in data:
        return Action(type="finished", inputs={"answer": text})
    return _to_action(data)

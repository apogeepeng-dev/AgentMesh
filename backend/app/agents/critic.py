"""Critic Agent（VLM 评分，对应 PROJECT_PLAN §7.1 / §13）。"""

from __future__ import annotations

import json
from dataclasses import dataclass

from app.operators.image import ImageOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.tool.registry import ToolManager

CRITIC_INSTRUCTIONS = (
    "你是图像评审 Agent，观察生成的图片，输出 JSON："
    '{"passed": true/false, "score": 0-1, "suggestions": "改进建议"}'
)


@dataclass
class CriticResult:
    """Critic 的评分结论（驱动 refine 循环）。"""

    passed: bool
    score: float
    suggestions: str = ""


def parse_critic_result(answer: str) -> CriticResult:
    """把 Critic 的最终回答解析成结构化结论。

    解析失败（非 JSON）按"未通过"兜底——审不出结论就保守拒绝，靠 refine 上限兜底。
    """
    try:
        data = json.loads(answer)
    except (json.JSONDecodeError, TypeError):
        return CriticResult(passed=False, score=0.0, suggestions="<unparseable>")
    if not isinstance(data, dict):
        return CriticResult(passed=False, score=0.0, suggestions="<unparseable>")
    return CriticResult(
        passed=bool(data.get("passed", False)),
        score=float(data.get("score", 0.0)),
        suggestions=str(data.get("suggestions", "")),
    )


def build_critic_agent(
    model: AgentModel,
    client: ModelClient,
    image_bytes: bytes,
    instructions: str = CRITIC_INSTRUCTIONS,
) -> Agent:
    """构建一个 Critic Agent：ImageOperator 提供生成图，VLM 评分。"""
    return Agent(
        instructions=instructions,
        model=model,
        client=client,
        tool_manager=ToolManager(),
        operator=ImageOperator(image_bytes=image_bytes),
        event_stream=EventStreamProcessor(),
    )

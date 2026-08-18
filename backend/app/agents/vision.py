"""Vision Agent（图片理解 / OCR，对应 PROJECT_PLAN §7.1）。"""

from __future__ import annotations

from app.operators.image import ImageOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.tool.registry import ToolManager

VISION_INSTRUCTIONS = "你是视觉分析 Agent，负责理解图片内容、OCR 识别文字。"


def build_vision_agent(
    model: AgentModel,
    client: ModelClient,
    image_bytes: bytes,
    instructions: str = VISION_INSTRUCTIONS,
) -> Agent:
    """构建一个 Vision Agent：ImageOperator 提供图片，VLM 模型理解图片。"""
    return Agent(
        instructions=instructions,
        model=model,
        client=client,
        tool_manager=ToolManager(),
        operator=ImageOperator(image_bytes=image_bytes),
        event_stream=EventStreamProcessor(),
    )

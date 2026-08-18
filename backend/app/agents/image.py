"""Image Agent（图像生成，对应 PROJECT_PLAN §7.1 / §13）。"""

from __future__ import annotations

from app.operators.image import ImageOperator
from app.operators.image_provider import ImageProvider
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.tool.registry import ToolManager

IMAGE_INSTRUCTIONS = "你是图像生成 Agent，负责根据需求生成图片。"


def build_image_agent(
    model: AgentModel,
    client: ModelClient,
    provider: ImageProvider,
    instructions: str = IMAGE_INSTRUCTIONS,
) -> Agent:
    """构建一个 Image Agent：ImageOperator + ImageProvider 生成图片。"""
    return Agent(
        instructions=instructions,
        model=model,
        client=client,
        tool_manager=ToolManager(),
        operator=ImageOperator(provider=provider),
        event_stream=EventStreamProcessor(),
    )

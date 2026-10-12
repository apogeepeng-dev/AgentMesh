"""ToolCallEngine 三策略 + 工厂。"""

from app.runtime.tool.engine.base import (
    ParsedModelResponse,
    StreamChunk,
    StreamState,
    ToolCallArgDelta,
    ToolCallEngine,
    ToolCallEngineType,
    tool_result_content,
    tool_schema,
)
from app.runtime.tool.engine.native import NativeToolCallEngine
from app.runtime.tool.engine.prompt import PromptEngineeringEngine
from app.runtime.tool.engine.structured import StructuredOutputEngine


def create_tool_call_engine(engine_type: ToolCallEngineType | str) -> ToolCallEngine:
    """按策略类型构造引擎。"""
    if isinstance(engine_type, str):
        engine_type = ToolCallEngineType(engine_type)
    if engine_type is ToolCallEngineType.NATIVE:
        return NativeToolCallEngine()
    if engine_type is ToolCallEngineType.PROMPT_ENGINEERING:
        return PromptEngineeringEngine()
    if engine_type is ToolCallEngineType.STRUCTURED_OUTPUTS:
        return StructuredOutputEngine()
    raise ValueError(f"Unknown tool call engine type: {engine_type}")


__all__ = [
    "NativeToolCallEngine",
    "ParsedModelResponse",
    "PromptEngineeringEngine",
    "StreamChunk",
    "StreamState",
    "StructuredOutputEngine",
    "ToolCallArgDelta",
    "ToolCallEngine",
    "ToolCallEngineType",
    "create_tool_call_engine",
    "tool_result_content",
    "tool_schema",
]

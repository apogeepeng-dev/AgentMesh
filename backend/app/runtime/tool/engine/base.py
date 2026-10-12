"""ToolCallEngine 抽象（对应 tarko `tool-call-engine.ts`）。

三种策略解决同一个问题：如何让模型「调用工具」。
- native：依赖模型的 function calling（响应里的 `tool_calls` 字段）
- prompt_engineering：无 function calling 能力时，把工具 schema 写进 system prompt，让模型输出 JSON
- structured_outputs：用 `response_format=json_object` 强制模型按结构输出

无论哪种策略，最终都产出统一的 :class:`ParsedModelResponse`，上层（Agent 主循环）
不关心策略差异。
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, PrivateAttr

from app.runtime.tool.base import Tool, ToolCall, ToolResult


class ToolCallEngineType(StrEnum):
    NATIVE = "native"
    PROMPT_ENGINEERING = "prompt_engineering"
    STRUCTURED_OUTPUTS = "structured_outputs"


class ParsedModelResponse(BaseModel):
    """一次模型响应的解析结果（三种策略统一产出此结构）。"""

    content: str = ""
    reasoning_content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    finish_reason: str | None = None
    raw_content: Any = None


class StreamState(BaseModel):
    """流式解析的累计状态。"""

    content: str = ""
    reasoning_content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    finish_reason: str | None = None
    # 流式过程中 tool call 的 arguments 是分片 JSON 字符串，需要临时缓冲（不参与序列化）
    _arg_buffers: dict[int, str] = PrivateAttr(default_factory=dict)


class ToolCallArgDelta(BaseModel):
    """工具调用参数的一个分片（对应 tarko `StreamingToolCallUpdate` 的 arguments 部分）。

    流式构建工具调用时，``arguments`` 是一个字符一个字符（严格说是一片一片）
    到达的 JSON 字符串。``tool_calls_delta`` 里的 ToolCall 在流结束前
    ``arguments`` 一直是空的（要等 ``finalize_stream`` 才能 JSON 解析），
    所以参数**增量**必须单独承载，否则前端拿不到"正在写参数"的实时反馈。
    """

    index: int  # 第几个 tool call（native 协议按 index 归位）
    tool_call_id: str = ""
    arguments_delta: str = ""


class StreamChunk(BaseModel):
    """一次流式增量处理后要对外广播的增量。"""

    content_delta: str = ""
    reasoning_delta: str = ""
    tool_calls_delta: list[ToolCall] = Field(default_factory=list)
    #: 仅 native 策略会填充（prompt / structured 策略不做逐片参数解析，见各引擎说明）
    argument_deltas: list[ToolCallArgDelta] = Field(default_factory=list)


def tool_schema(tool: Tool) -> dict[str, Any]:
    """把 Tool 转成 OpenAI function-calling 的 tool schema。"""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


def tool_result_content(result: ToolResult) -> str:
    """把工具结果统一序列化为字符串，作为历史消息的 content。"""
    payload = {"error": result.error} if result.error is not None else {"result": result.result}
    return json.dumps(payload, ensure_ascii=False, default=str)


class ToolCallEngine(ABC):
    """工具调用引擎抽象：让「模型调用工具」这件事在策略间可替换。"""

    engine_type: ToolCallEngineType

    @abstractmethod
    def prepare_prompt(self, instructions: str, tools: list[Tool]) -> str:
        """构建 system prompt：基础指令 + 策略特定的工具调用说明。"""

    @abstractmethod
    def prepare_request(
        self, messages: list[dict[str, Any]], tools: list[Tool], params: dict[str, Any]
    ) -> dict[str, Any]:
        """构建 OpenAI 请求：注入 tools / response_format 等策略特定字段。"""

    def init_stream_state(self) -> StreamState:
        """初始化流式累计状态（三种策略共用同一结构）。"""
        return StreamState()

    @abstractmethod
    def process_stream_chunk(self, chunk: dict[str, Any], state: StreamState) -> StreamChunk:
        """处理一个流式 chunk，更新 state 并返回要广播的增量。"""

    @abstractmethod
    def finalize_stream(self, state: StreamState) -> ParsedModelResponse:
        """流式结束，把累计状态解析成最终响应。"""

    @abstractmethod
    def parse_model_response(self, response: dict[str, Any]) -> ParsedModelResponse:
        """解析一次非流式模型响应。"""

    @abstractmethod
    def build_historical_assistant_message(self, parsed: ParsedModelResponse) -> dict[str, Any]:
        """把解析结果转成历史 assistant 消息。"""

    @abstractmethod
    def build_historical_tool_result_messages(
        self, tool_results: list[ToolResult]
    ) -> list[dict[str, Any]]:
        """把工具结果转成历史消息（native 用 tool 角色，其余用 user 角色）。"""

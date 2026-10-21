"""Structured Output 工具调用引擎：response_format=json_object，强制模型输出结构化 JSON。
有些模型支持 JSON Mode，但不支持 Function Calling
用 JSON Schema 约束输出，自己解析成工具调用
"""

from __future__ import annotations

import json
from typing import Any

from app.runtime.tool.base import Tool, ToolCall, ToolResult
from app.runtime.tool.engine.base import (
    ParsedModelResponse,
    StreamChunk,
    StreamState,
    ToolCallEngine,
    ToolCallEngineType,
    tool_result_content,
)


class StructuredOutputEngine(ToolCallEngine):
    """structured_outputs 策略：用 ``response_format=json_object`` 强制结构化输出。

    兼容性说明：完整 JSON Schema 的 ``json_schema`` 响应格式是 OpenAI 特有，
    为兼容 DeepSeek/Qwen 等，这里用最通用的 ``{"type": "json_object"}``，
    schema 约定写进 system prompt。
    """

    engine_type = ToolCallEngineType.STRUCTURED_OUTPUTS

    def prepare_prompt(self, instructions: str, tools: list[Tool]) -> str:
        schemas = json.dumps(
            [
                {"name": t.name, "description": t.description, "parameters": t.parameters}
                for t in tools
            ],
            ensure_ascii=False,
            indent=2,
        )
        return (
            f"{instructions}\n\n"
            "You MUST respond with a single JSON object matching this schema:\n"
            '{"tool_call": {"name": string, "arguments": object} | null, "answer": string | null}\n'
            "If you need to call a tool, set `tool_call` and leave `answer` null. "
            "Otherwise set `answer` and leave `tool_call` null.\n\n"
            f"Available tools (JSON Schema):\n{schemas}\n"
        )

    def prepare_request(
        self, messages: list[dict[str, Any]], tools: list[Tool], params: dict[str, Any]
    ) -> dict[str, Any]:
        return {**params, "messages": messages, "response_format": {"type": "json_object"}}

    def process_stream_chunk(self, chunk: dict[str, Any], state: StreamState) -> StreamChunk:
        # 结构化输出流式：累计 JSON 文本，结束统一解析
        choice = chunk.get("choices", [{}])[0] if chunk.get("choices") else {}
        delta = choice.get("delta") or {}
        out = StreamChunk()
        if delta.get("content"):
            state.content += delta["content"]
            out.content_delta = delta["content"]
        if delta.get("reasoning_content"):
            state.reasoning_content += delta["reasoning_content"]
            out.reasoning_delta = delta["reasoning_content"]
        if choice.get("finish_reason"):
            state.finish_reason = choice["finish_reason"]
        return out

    def finalize_stream(self, state: StreamState) -> ParsedModelResponse:
        return self._parse_content(state.content, state.reasoning_content, state.finish_reason)

    def parse_model_response(self, response: dict[str, Any]) -> ParsedModelResponse:
        choice = response.get("choices", [{}])[0] if response.get("choices") else {}
        message = choice.get("message") or {}
        return self._parse_content(
            message.get("content") or "",
            message.get("reasoning_content"),
            choice.get("finish_reason"),
        )

    def build_historical_assistant_message(self, parsed: ParsedModelResponse) -> dict[str, Any]:
        if parsed.tool_calls:
            tc = parsed.tool_calls[0]
            content = json.dumps(
                {"tool_call": {"name": tc.name, "arguments": tc.arguments}, "answer": None},
                ensure_ascii=False,
            )
        else:
            content = json.dumps({"tool_call": None, "answer": parsed.content}, ensure_ascii=False)
        return {"role": "assistant", "content": content}

    def build_historical_tool_result_messages(
        self, tool_results: list[ToolResult]
    ) -> list[dict[str, Any]]:
        return [
            {"role": "user", "content": f"Tool `{r.name}` result: {tool_result_content(r)}"}
            for r in tool_results
        ]

    def _parse_content(
        self, content: str, reasoning_content: str | None, finish_reason: str | None
    ) -> ParsedModelResponse:
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return ParsedModelResponse(
                content=content,
                reasoning_content=reasoning_content,
                finish_reason=finish_reason,
            )
        tool_call = data.get("tool_call")
        tool_calls: list[ToolCall] = []
        if tool_call and tool_call.get("name"):
            tool_calls = [
                ToolCall(name=tool_call["name"], arguments=tool_call.get("arguments") or {})
            ]
        return ParsedModelResponse(
            content=data.get("answer") or "",
            reasoning_content=reasoning_content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
        )

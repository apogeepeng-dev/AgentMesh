"""Prompt Engineering 工具调用引擎：把工具 schema 写进 system prompt，让模型输出 JSON。
有些模型只支持纯文本，不支持function calling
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

_START = "<tool_calls>"
_END = "</tool_calls>"


class PromptEngineeringEngine(ToolCallEngine):
    """prompt_engineering 策略：模型不支持 function calling 时，用文本标记 + JSON 约定工具调用。"""

    engine_type = ToolCallEngineType.PROMPT_ENGINEERING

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
            "## Tools\n"
            f"{schemas}\n\n"
            "To call a tool, output EXACTLY this format and nothing else:\n"
            f"{_START}\n"
            '{"tool_calls": [{"name": "TOOL_NAME", "arguments": {...}}]}\n'
            f"{_END}\n"
        )

    def prepare_request(
        self, messages: list[dict[str, Any]], tools: list[Tool], params: dict[str, Any]
    ) -> dict[str, Any]:
        return {**params, "messages": messages}  # 不传 tools 字段

    def process_stream_chunk(self, chunk: dict[str, Any], state: StreamState) -> StreamChunk:
        # prompt 引擎流式只累计正文，最后统一解析（无需逐 token 处理标记）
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
            content = (
                f"{_START}\n"
                + json.dumps(
                    {
                        "tool_calls": [
                            {"name": tc.name, "arguments": tc.arguments} for tc in parsed.tool_calls
                        ]
                    },
                    ensure_ascii=False,
                )
                + f"\n{_END}"
            )
        else:
            content = parsed.content
        return {"role": "assistant", "content": content}

    def build_historical_tool_result_messages(
        self, tool_results: list[ToolResult]
    ) -> list[dict[str, Any]]:
        # 无原生 tool 角色，用 user 消息回传结果
        return [
            {"role": "user", "content": f"Tool `{r.name}` result: {tool_result_content(r)}"}
            for r in tool_results
        ]

    def _parse_content(
        self, content: str, reasoning_content: str | None, finish_reason: str | None
    ) -> ParsedModelResponse:
        clean, tool_calls = self._extract(content)
        return ParsedModelResponse(
            content=clean,
            reasoning_content=reasoning_content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
        )

    @staticmethod
    def _extract(content: str) -> tuple[str, list[ToolCall]]:
        """从正文中抽出 ``<tool_calls>...</tool_calls>`` 块，返回（剩余正文, 工具调用列表）。"""
        start = content.find(_START)
        end = content.find(_END)
        if start == -1 or end == -1 or end <= start:
            return content.strip(), []
        clean = (content[:start] + content[end + len(_END) :]).strip()
        raw = content[start + len(_START) : end].strip()
        try:
            data = json.loads(raw)
            tool_calls = [
                ToolCall(name=tc["name"], arguments=tc.get("arguments", {}))
                for tc in data["tool_calls"]
            ]
        except (json.JSONDecodeError, KeyError, TypeError):
            tool_calls = []
        return clean, tool_calls

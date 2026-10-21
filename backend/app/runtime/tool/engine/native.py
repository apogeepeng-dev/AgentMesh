"""Native 工具调用引擎：依赖模型的 function calling。"""

from __future__ import annotations

import json
from typing import Any

from app.runtime.tool.base import Tool, ToolCall, ToolResult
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


class NativeToolCallEngine(ToolCallEngine):
    """native 策略：工具通过请求的 `tools` 字段传入，响应读取 `tool_calls`。"""

    engine_type = ToolCallEngineType.NATIVE

    def prepare_prompt(self, instructions: str, tools: list[Tool]) -> str:
        return instructions  # native 模式工具走 tools 字段，无需写入 prompt

    def prepare_request(
        self, messages: list[dict[str, Any]], tools: list[Tool], params: dict[str, Any]
    ) -> dict[str, Any]:
        return {**params, "messages": messages, "tools": [tool_schema(t) for t in tools]}
    # 将 tools 从 Tool 对象转换为符合 schema 的字典, OpenAI API 要的是 JSON Schema 格式的工具描述

    # 逐 chunk 处理 SSE 流，累积内容、推理内容和工具调用
    def process_stream_chunk(self, chunk: dict[str, Any], state: StreamState) -> StreamChunk:
        choice = chunk.get("choices", [{}])[0] if chunk.get("choices") else {}
        delta = choice.get("delta") or {}
        out = StreamChunk()
        if delta.get("content"):
            out.content_delta = delta["content"]
            state.content += delta["content"]
        if delta.get("reasoning_content"):
            out.reasoning_delta = delta["reasoning_content"]
            state.reasoning_content += delta["reasoning_content"]
        for tc in delta.get("tool_calls") or []:
            idx = tc.get("index", 0)
            # 按 index 补齐占位 ToolCall，容纳乱序到达的 tool call 分片
            while len(state.tool_calls) <= idx:
                state.tool_calls.append(ToolCall(name="", arguments={}))
                state._arg_buffers[len(state.tool_calls) - 1] = ""
            cur = state.tool_calls[idx]
            if tc.get("id"):
                cur.id = tc["id"]
            if tc.get("function", {}).get("name"):
                cur.name = tc["function"]["name"]
            if tc.get("function", {}).get("arguments"):
                fragment = tc["function"]["arguments"]
                state._arg_buffers[idx] += fragment
                # 参数增量单独广播：流结束前 cur.arguments 一直是空的
                out.argument_deltas.append(
                    ToolCallArgDelta(index=idx, tool_call_id=cur.id, arguments_delta=fragment)
                )
            out.tool_calls_delta.append(cur.model_copy(deep=True))
        if choice.get("finish_reason"):
            state.finish_reason = choice["finish_reason"]
        return out

    def finalize_stream(self, state: StreamState) -> ParsedModelResponse:
        for idx, buf in state._arg_buffers.items():
            if idx < len(state.tool_calls):
                state.tool_calls[idx].arguments = self._parse_arguments(buf)
        return ParsedModelResponse(
            content=state.content,
            reasoning_content=state.reasoning_content or None,
            tool_calls=[tc for tc in state.tool_calls if tc.name],
            finish_reason=state.finish_reason,
        )
    # 处理非流式响应
    def parse_model_response(self, response: dict[str, Any]) -> ParsedModelResponse:
        choice = response.get("choices", [{}])[0] if response.get("choices") else {}
        message = choice.get("message") or {}
        tool_calls: list[ToolCall] = []
        for tc in message.get("tool_calls") or []:
            fn = tc.get("function") or {}
            kwargs: dict[str, Any] = {
                "name": fn.get("name", ""),
                "arguments": self._parse_arguments(fn.get("arguments", "")),
            }
            if tc.get("id"):
                kwargs["id"] = tc["id"]
            tool_calls.append(ToolCall(**kwargs))
        return ParsedModelResponse(
            content=message.get("content") or "",
            reasoning_content=message.get("reasoning_content"),
            tool_calls=[tc for tc in tool_calls if tc.name],
            finish_reason=choice.get("finish_reason"),
        )
    # 把解析后的模型响应重新序列化成历史消息，用于下一轮对话
    def build_historical_assistant_message(self, parsed: ParsedModelResponse) -> dict[str, Any]:
        msg: dict[str, Any] = {"role": "assistant", "content": parsed.content or None}
        if parsed.tool_calls:
            msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                    },
                }
                for tc in parsed.tool_calls
            ]
        return msg
    # 把工具执行结果序列化成 OpenAI 协议要求的 role: "tool" 消息,每个消息都要带tool_call_id
    def build_historical_tool_result_messages(
        self, tool_results: list[ToolResult]
    ) -> list[dict[str, Any]]:
        return [
            {"role": "tool", "tool_call_id": r.tool_call_id, "content": tool_result_content(r)}
            for r in tool_results
        ]

    @staticmethod
    def _parse_arguments(raw: Any) -> dict[str, Any]:
        if isinstance(raw, dict):
            return raw
        if not raw or not str(raw).strip():
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

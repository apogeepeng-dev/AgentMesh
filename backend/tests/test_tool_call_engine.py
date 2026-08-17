"""ToolCallEngine 三策略单测：prepare / parse / 流式 / 历史重建。"""

from __future__ import annotations

from app.runtime.tool.base import Tool, ToolResult
from app.runtime.tool.engine import (
    NativeToolCallEngine,
    PromptEngineeringEngine,
    StructuredOutputEngine,
    ToolCallEngineType,
    create_tool_call_engine,
)


async def _echo(text: str) -> str:
    return text


def _tools() -> list[Tool]:
    return [Tool(name="echo", description="回声", parameters={"type": "object"}, function=_echo)]


# ---- native ----
def test_native_prepare_request_injects_tools() -> None:
    engine = NativeToolCallEngine()
    assert engine.engine_type is ToolCallEngineType.NATIVE
    assert engine.prepare_prompt("do X", _tools()) == "do X"
    request = engine.prepare_request([{"role": "user", "content": "hi"}], _tools(), {"model": "m"})
    assert request["tools"][0]["function"]["name"] == "echo"
    assert "response_format" not in request


def test_native_parse_model_response() -> None:
    engine = NativeToolCallEngine()
    response = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "echo", "arguments": '{"text": "hi"}'},
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ]
    }
    parsed = engine.parse_model_response(response)
    assert parsed.finish_reason == "tool_calls"
    assert parsed.tool_calls[0].name == "echo"
    assert parsed.tool_calls[0].arguments == {"text": "hi"}
    assert parsed.tool_calls[0].id == "call_1"


def test_native_streaming_accumulates_tool_call() -> None:
    engine = NativeToolCallEngine()
    state = engine.init_stream_state()
    engine.process_stream_chunk(
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "function": {"name": "echo", "arguments": '{"text":'},
                            }
                        ]
                    }
                }
            ]
        },
        state,
    )
    engine.process_stream_chunk(
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {"index": 0, "function": {"arguments": '"hi"}'}},
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        },
        state,
    )
    parsed = engine.finalize_stream(state)
    assert parsed.tool_calls[0].name == "echo"
    assert parsed.tool_calls[0].arguments == {"text": "hi"}
    assert parsed.finish_reason == "tool_calls"


def test_native_historical_messages() -> None:
    engine = NativeToolCallEngine()
    response = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "function": {"name": "echo", "arguments": '{"text": "hi"}'},
                        }
                    ]
                },
                "finish_reason": "tool_calls",
            }
        ]
    }
    parsed = engine.parse_model_response(response)
    assistant = engine.build_historical_assistant_message(parsed)
    assert assistant["role"] == "assistant"
    assert assistant["tool_calls"][0]["id"] == "call_1"
    results = engine.build_historical_tool_result_messages(
        [ToolResult(tool_call_id="call_1", name="echo", result="hi")]
    )
    assert results[0]["role"] == "tool"
    assert results[0]["tool_call_id"] == "call_1"


# ---- prompt engineering ----
def test_prompt_engineering_prepare_prompt_contains_tool() -> None:
    engine = PromptEngineeringEngine()
    prompt = engine.prepare_prompt("do X", _tools())
    assert "echo" in prompt
    assert "<tool_calls>" in prompt
    request = engine.prepare_request([], _tools(), {"model": "m"})
    assert "tools" not in request  # 不依赖原生 function calling


def test_prompt_engineering_parse_extracts_tool_call() -> None:
    engine = PromptEngineeringEngine()
    content = (
        "Let me call a tool.\n"
        "<tool_calls>\n"
        '{"tool_calls": [{"name": "echo", "arguments": {"text": "hi"}}]}\n'
        "</tool_calls>"
    )
    response = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
    parsed = engine.parse_model_response(response)
    assert parsed.tool_calls[0].name == "echo"
    assert parsed.tool_calls[0].arguments == {"text": "hi"}
    assert parsed.content == "Let me call a tool."


def test_prompt_engineering_historical_messages_use_user_role() -> None:
    engine = PromptEngineeringEngine()
    content = (
        "<tool_calls>\n"
        '{"tool_calls": [{"name": "echo", "arguments": {}}]}\n'
        "</tool_calls>"
    )
    parsed = engine.parse_model_response(
        {"choices": [{"message": {"content": content}}]}
    )
    assistant = engine.build_historical_assistant_message(parsed)
    assert assistant["role"] == "assistant"
    assert "<tool_calls>" in assistant["content"]
    results = engine.build_historical_tool_result_messages(
        [ToolResult(tool_call_id="c", name="echo", result="hi")]
    )
    assert results[0]["role"] == "user"


# ---- structured output ----
def test_structured_prepare_request_sets_json_object() -> None:
    engine = StructuredOutputEngine()
    request = engine.prepare_request([], _tools(), {"model": "m"})
    assert request["response_format"] == {"type": "json_object"}
    assert "tools" not in request


def test_structured_parse_tool_call() -> None:
    engine = StructuredOutputEngine()
    content = '{"tool_call": {"name": "echo", "arguments": {"text": "hi"}}, "answer": null}'
    parsed = engine.parse_model_response(
        {"choices": [{"message": {"content": content}}]}
    )
    assert parsed.tool_calls[0].name == "echo"
    assert parsed.tool_calls[0].arguments == {"text": "hi"}


def test_structured_parse_answer() -> None:
    engine = StructuredOutputEngine()
    parsed = engine.parse_model_response(
        {"choices": [{"message": {"content": '{"tool_call": null, "answer": "done!"}'}}]}
    )
    assert parsed.tool_calls == []
    assert parsed.content == "done!"


# ---- 工厂 ----
def test_create_tool_call_engine_factory() -> None:
    assert isinstance(create_tool_call_engine("native"), NativeToolCallEngine)
    assert isinstance(
        create_tool_call_engine(ToolCallEngineType.PROMPT_ENGINEERING), PromptEngineeringEngine
    )
    assert isinstance(create_tool_call_engine("structured_outputs"), StructuredOutputEngine)

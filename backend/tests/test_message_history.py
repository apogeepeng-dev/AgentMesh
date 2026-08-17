"""MessageHistory 单测：事件 → OpenAI 消息重建。"""

from __future__ import annotations

from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.memory.message_history import MessageHistory
from app.runtime.tool.engine import NativeToolCallEngine, PromptEngineeringEngine


def test_empty_history_only_system() -> None:
    stream = EventStreamProcessor()
    history = MessageHistory(stream).to_message_history(NativeToolCallEngine(), "You are a bot")
    assert history == [{"role": "system", "content": "You are a bot"}]


def test_user_and_assistant() -> None:
    stream = EventStreamProcessor()
    stream.create_event(EventType.USER_MESSAGE, {"content": "hello"})
    stream.create_event(EventType.ASSISTANT_MESSAGE, {"content": "hi there"})
    history = MessageHistory(stream).to_message_history(NativeToolCallEngine(), None)
    assert history == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi there"},
    ]


def test_native_tool_call_history() -> None:
    stream = EventStreamProcessor()
    stream.create_event(EventType.USER_MESSAGE, {"content": "echo hi"})
    stream.create_event(
        EventType.ASSISTANT_MESSAGE,
        {
            "content": None,
            "tool_calls": [{"id": "call_1", "name": "echo", "arguments": {"text": "hi"}}],
        },
    )
    stream.create_event(
        EventType.TOOL_RESULT,
        {"tool_call_id": "call_1", "name": "echo", "result": "hi"},
    )
    history = MessageHistory(stream).to_message_history(NativeToolCallEngine(), None)
    assert history[0] == {"role": "user", "content": "echo hi"}
    assert history[1]["role"] == "assistant"
    assert history[1]["tool_calls"][0]["id"] == "call_1"
    assert history[2]["role"] == "tool"
    assert history[2]["tool_call_id"] == "call_1"


def test_prompt_engineering_tool_result_uses_user_role() -> None:
    stream = EventStreamProcessor()
    stream.create_event(
        EventType.ASSISTANT_MESSAGE,
        {
            "content": "<tool_calls>...</tool_calls>",
            "tool_calls": [{"id": "c", "name": "echo", "arguments": {}}],
        },
    )
    stream.create_event(
        EventType.TOOL_RESULT,
        {"tool_call_id": "c", "name": "echo", "result": "hi"},
    )
    history = MessageHistory(stream).to_message_history(PromptEngineeringEngine(), None)
    assert history[-1]["role"] == "user"


def test_screenshot_limit_keeps_latest() -> None:
    stream = EventStreamProcessor()
    for i in range(6):
        stream.create_event(
            EventType.ENVIRONMENT_INPUT, {"type": "screenshot", "content": f"data:image/{i}"}
        )
    history = MessageHistory(stream, max_images_count=3).to_message_history(
        NativeToolCallEngine(), None
    )
    image_messages = [
        m for m in history if m["role"] == "user" and isinstance(m["content"], list)
    ]
    assert len(image_messages) == 3
    urls = [m["content"][0]["image_url"]["url"] for m in image_messages]
    assert urls == ["data:image/3", "data:image/4", "data:image/5"]


def test_streaming_and_system_events_ignored() -> None:
    stream = EventStreamProcessor()
    stream.create_event(EventType.USER_MESSAGE, {"content": "hi"})
    stream.create_event(EventType.ASSISTANT_STREAMING_MESSAGE, {"content": "h"})
    stream.create_event(EventType.SYSTEM, {"content": "noise"})
    stream.create_event(EventType.ASSISTANT_MESSAGE, {"content": "hi!"})
    history = MessageHistory(stream).to_message_history(NativeToolCallEngine(), None)
    assert len(history) == 2  # 仅 user + assistant

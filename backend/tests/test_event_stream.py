"""EventStreamProcessor 单测：写入/读取/广播/订阅/退订/dispose。"""

from __future__ import annotations

from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType


def test_send_and_get_events() -> None:
    stream = EventStreamProcessor()
    stream.create_event(EventType.AGENT_RUN_START)
    stream.create_event(EventType.TOOL_CALL, {"name": "echo"})

    events = stream.get_events()
    assert len(events) == 2
    assert events[0].type == EventType.AGENT_RUN_START
    assert stream.get_latest_event() is not None
    assert stream.get_latest_event().type == EventType.TOOL_CALL


def test_get_events_by_type() -> None:
    stream = EventStreamProcessor()
    stream.create_event(EventType.TOOL_CALL)
    stream.create_event(EventType.TOOL_RESULT)
    stream.create_event(EventType.TOOL_RESULT)
    assert len(stream.get_events_by_type(EventType.TOOL_RESULT)) == 2


def test_subscribe_receives_all_events() -> None:
    stream = EventStreamProcessor()
    received: list[EventType] = []
    stream.subscribe(lambda event: received.append(event.type))
    stream.create_event(EventType.USER_MESSAGE)
    stream.create_event(EventType.FINAL_ANSWER)
    assert received == [EventType.USER_MESSAGE, EventType.FINAL_ANSWER]


def test_subscribe_to_types_filters() -> None:
    stream = EventStreamProcessor()
    received: list[EventType] = []
    stream.subscribe_to_types([EventType.TOOL_RESULT], lambda event: received.append(event.type))
    stream.create_event(EventType.TOOL_CALL)
    stream.create_event(EventType.TOOL_RESULT)
    assert received == [EventType.TOOL_RESULT]


def test_subscribe_to_streaming_events_filters() -> None:
    stream = EventStreamProcessor()
    received: list[EventType] = []
    stream.subscribe_to_streaming_events(lambda event: received.append(event.type))
    stream.create_event(EventType.ASSISTANT_STREAMING_MESSAGE)
    stream.create_event(EventType.ASSISTANT_MESSAGE)  # 非 streaming，不应收到
    assert received == [EventType.ASSISTANT_STREAMING_MESSAGE]


def test_unsubscribe_stops_delivery() -> None:
    stream = EventStreamProcessor()
    received: list[EventType] = []
    unsubscribe = stream.subscribe(lambda event: received.append(event.type))
    stream.create_event(EventType.SYSTEM)
    unsubscribe()
    unsubscribe()  # 幂等，不应报错
    stream.create_event(EventType.SYSTEM)
    assert received == [EventType.SYSTEM]


def test_dispose_stops_delivery_and_clears() -> None:
    stream = EventStreamProcessor()
    received: list[EventType] = []
    stream.subscribe(lambda event: received.append(event.type))
    stream.create_event(EventType.SYSTEM)
    stream.dispose()
    stream.create_event(EventType.SYSTEM)  # dispose 后成为 no-op
    assert received == [EventType.SYSTEM]
    assert stream.get_events() == []


def test_get_latest_tool_results() -> None:
    stream = EventStreamProcessor()
    stream.create_event(EventType.TOOL_CALL, {"name": "echo"})
    stream.create_event(EventType.TOOL_RESULT, {"name": "echo", "result": "hi"})
    stream.create_event(EventType.TOOL_RESULT, {"name": "echo", "result": "hi2"})
    assert len(stream.get_latest_tool_results()) == 2

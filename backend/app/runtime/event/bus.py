"""事件流实现（EventStreamProcessor，对应 tarko `event-stream`）。

事件流是 Runtime 的**唯一事实源**：内存中维护有序事件列表，并向三类订阅者广播。
前端渲染、记忆构建、持久化、回放都从这里读取或订阅，而不是各自维护一份状态。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.runtime.event.events import BaseEvent, EventType

# 实时流事件：subscribe_to_streaming_events 只收到这些（通常不持久化）
_STREAMING_EVENT_TYPES = frozenset(
    {
        EventType.ASSISTANT_STREAMING_MESSAGE,
        EventType.ASSISTANT_STREAMING_THINKING_MESSAGE,
        EventType.ASSISTANT_STREAMING_TOOL_CALL,
        EventType.FINAL_ANSWER_STREAMING,
    }
)

Listener = Callable[[BaseEvent], None]
Unsubscribe = Callable[[], None]


def is_streaming_event_type(event_type: EventType) -> bool:
    """判断事件类型是否属于实时流（通常不持久化，只做前端推流）。"""
    return event_type in _STREAMING_EVENT_TYPES


def _make_unsubscribe(bucket: list[Listener], listener: Listener) -> Unsubscribe:
    """构造一个幂等的退订函数：重复调用不会报错。"""

    def unsubscribe() -> None:
        if listener in bucket:
            bucket.remove(listener)

    return unsubscribe


class EventStreamProcessor:
    """事件的唯一事实源，向三类订阅者广播：

    - 全局订阅 ``subscribe``：收到所有事件
    - 类型订阅 ``subscribe_to_types``：只收到指定类型
    - 流式订阅 ``subscribe_to_streaming_events``：只收到 streaming 事件
    """

    def __init__(self) -> None:
        self._events: list[BaseEvent] = []
        self._listeners: list[Listener] = []
        self._type_listeners: dict[EventType, list[Listener]] = {}
        self._streaming_listeners: list[Listener] = []
        self._disposed = False

    # ---- 写入 ----
    def send_event(self, event: BaseEvent) -> None:
        """把事件写入列表并广播给所有匹配的订阅者。"""
        if self._disposed:
            return
        self._events.append(event)
        for listener in self._listeners:
            listener(event)
        for listener in self._type_listeners.get(event.type, ()):
            listener(event)
        if event.type in _STREAMING_EVENT_TYPES:
            for listener in self._streaming_listeners:
                listener(event)

    def create_event(self, event_type: EventType, data: dict[str, Any] | None = None) -> BaseEvent:
        """创建并发送一个事件，返回该事件（供调用方拿 id）。"""
        event = BaseEvent(type=event_type, data=data or {})
        self.send_event(event)
        return event

    # ---- 读取 ----
    def get_events(self) -> list[BaseEvent]:
        """返回全部事件的有序快照。"""
        return list(self._events)

    def get_latest_event(self) -> BaseEvent | None:
        """返回最近一个事件，没有则 None。"""
        return self._events[-1] if self._events else None

    def get_events_by_type(self, event_type: EventType) -> list[BaseEvent]:
        """按类型过滤事件（保持顺序）。"""
        return [event for event in self._events if event.type == event_type]

    def get_latest_tool_results(self) -> list[BaseEvent]:
        """返回全部工具结果事件（P2.5 MessageHistory 用它们重建消息）。"""
        return self.get_events_by_type(EventType.TOOL_RESULT)

    # ---- 订阅 ----
    def subscribe(self, listener: Listener) -> Unsubscribe:
        """订阅全部事件，返回退订函数。"""
        self._listeners.append(listener)
        return _make_unsubscribe(self._listeners, listener)

    def subscribe_to_types(
        self, event_types: list[EventType] | tuple[EventType, ...], listener: Listener
    ) -> Unsubscribe:
        """订阅指定类型的事件，返回退订函数。"""
        buckets: list[list[Listener]] = []
        for event_type in event_types:
            bucket = self._type_listeners.setdefault(event_type, [])
            bucket.append(listener)
            buckets.append(bucket)

        def unsubscribe() -> None:
            for bucket in buckets:
                if listener in bucket:
                    bucket.remove(listener)

        return unsubscribe

    def subscribe_to_streaming_events(self, listener: Listener) -> Unsubscribe:
        """只订阅 streaming 事件，返回退订函数。"""
        self._streaming_listeners.append(listener)
        return _make_unsubscribe(self._streaming_listeners, listener)

    # ---- 清理 ----
    def dispose(self) -> None:
        """清空订阅者与事件，之后 send_event 变成 no-op。"""
        self._disposed = True
        self._listeners.clear()
        self._type_listeners.clear()
        self._streaming_listeners.clear()
        self._events.clear()

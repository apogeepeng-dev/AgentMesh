"""子 Agent 事件桥：把子流里的语义事件转发到父流。

为什么不能直接复用父流：
- 子 Agent 的 ``MessageHistory`` 必须只看自己的事件，否则父对话会被子任务污染；
- 父 Agent 的 Trace 又需要看到子 Agent 在做什么。

所以子 Agent 用独立 ``EventStreamProcessor`` 做历史，桥接层把语义事件包成父流里的
``SYSTEM`` 事件（``event="subagent_event"``），带 ``span_id`` / ``role``。
父流的 ``MessageHistory`` 会忽略 ``SYSTEM``，不会把子对话当自己的消息。
"""

from __future__ import annotations

from typing import Any

from app.runtime.event.bus import EventStreamProcessor, is_streaming_event_type
from app.runtime.event.events import BaseEvent, EventType

#: 不转发的高频/生命周期事件（子 Agent 的 started/finished 由 runner 单独发）
_SKIP_TYPES = frozenset(
    {
        EventType.AGENT_RUN_START,
        EventType.AGENT_RUN_END,
        EventType.USER_MESSAGE,
    }
)


def _preview(value: Any, limit: int = 800, depth: int = 0) -> Any:
    """把子事件 data 压成可安全放进父 Trace 的小对象。"""
    if depth > 3:
        return "…"
    if isinstance(value, str):
        if value.startswith("data:image"):
            return "[image]"
        return value if len(value) <= limit else value[:limit] + "…"
    if isinstance(value, bytes):
        return "[bytes]"
    if isinstance(value, dict):
        return {
            str(key): _preview(item, limit=limit, depth=depth + 1)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_preview(item, limit=limit, depth=depth + 1) for item in value[:20]]
    return value


class SubagentEventBridge:
    """把子事件转发到父事件流（带 span/role 元数据）。"""

    def __init__(
        self,
        parent: EventStreamProcessor,
        *,
        span_id: str,
        role: str,
    ) -> None:
        self.parent = parent
        self.span_id = span_id
        self.role = role

    def forward(self, event: BaseEvent) -> None:
        if is_streaming_event_type(event.type) or event.type in _SKIP_TYPES:
            return
        self.parent.create_event(
            EventType.SYSTEM,
            {
                "event": "subagent_event",
                "span_id": self.span_id,
                "role": self.role,
                "child_type": event.type.value,
                "data": _preview(event.data),
                "child_timestamp": event.timestamp,
            },
        )

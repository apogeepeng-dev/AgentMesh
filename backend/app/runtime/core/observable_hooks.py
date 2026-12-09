"""把 Agent 生命周期 hooks 桥接成事件流里的可观测事件。

为什么需要这一层：
- ``AgentHooks`` 本身只是回调，调用方不订阅就什么都看不到；
- 前端 Trace 想展示“这一轮思考了什么、工具调了几次、动作耗时多少”，
  需要结构化事件，而不是让每个消费者自己猜。

这里统一发 ``SYSTEM`` 事件，``data.event="hook"``，字段：
``hook`` / ``phase``（可选）/ 业务字段。前端把它渲染成薄薄一行 hook 记录。
"""

from __future__ import annotations

import json
from typing import Any

from app.runtime.core.hooks import AgentHooks
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType


def _preview(value: Any, limit: int = 300) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = str(value)
    return text[:limit] + ("…" if len(text) > limit else "")


def build_observable_hooks(event_stream: EventStreamProcessor) -> AgentHooks:
    """构造一组只负责发事件的 hooks（不改变 Agent 行为）。"""

    def emit(name: str, **data: Any) -> None:
        event_stream.create_event(
            EventType.SYSTEM,
            {"event": "hook", "hook": name, **data},
        )

    return AgentHooks(
        on_run_start=lambda message: emit(
            "on_run_start", input_chars=len(message or "")
        ),
        on_think=lambda parsed: emit(
            "on_think",
            content_chars=len(getattr(parsed, "content", "") or ""),
            reasoning_chars=len(getattr(parsed, "reasoning_content", "") or ""),
            tool_calls=len(getattr(parsed, "tool_calls", []) or []),
        ),
        before_action=lambda action: emit(
            "before_action",
            action=getattr(action, "type", ""),
            inputs=_preview(getattr(action, "inputs", {})),
        ),
        after_action=lambda action, error: emit(
            "after_action",
            action=getattr(action, "type", ""),
            error=f"{type(error).__name__}: {error}"[:300] if error else None,
        ),
        on_finish=lambda answer: emit("on_finish", answer_chars=len(answer or "")),
        on_error=lambda exc: emit(
            "on_error", error=f"{type(exc).__name__}: {exc}"[:300]
        ),
    )

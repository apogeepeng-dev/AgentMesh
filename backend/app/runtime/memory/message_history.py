"""消息历史重建（MessageHistory，对应 tarko `message-history.ts`）。

事件流是唯一事实源，本类只负责「读事件 → 产消息」，不写事件。
系统提示词在最前；随后按时间序把 USER / ASSISTANT / TOOL_RESULT / ENVIRONMENT_INPUT
事件转成 OpenAI 格式消息；streaming / system / plan 等事件不进入历史。
"""

from __future__ import annotations

from typing import Any

from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.tool.base import ToolCall, ToolResult
from app.runtime.tool.engine.base import ParsedModelResponse, ToolCallEngine


class MessageHistory:
    """从事件流重建 LLM 消息历史。"""

    def __init__(self, event_stream: EventStreamProcessor, max_images_count: int = 5) -> None:
        self._event_stream = event_stream
        self.max_images_count = max_images_count

    def to_message_history(
        self, engine: ToolCallEngine, system_prompt: str | None
    ) -> list[dict[str, Any]]:
        """把事件流重建为 OpenAI 消息列表（含 system 消息，如提供）。"""
        messages: list[dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        screenshot_ids = self._latest_screenshot_ids()
        for event in self._event_stream.get_events():
            if event.type == EventType.SYSTEM:
                # 摘要压缩事件带一份“摘要 + 近期消息”的快照。看到它就重置历史，
                # 否则下一轮会从事件流重建出被压缩掉的旧消息，压缩等于没做。
                if event.data.get("event") == "context_compacted":
                    messages = (
                        [{"role": "system", "content": system_prompt}]
                        if system_prompt
                        else []
                    )
                    snapshot = event.data.get("messages")
                    if isinstance(snapshot, list):
                        messages.extend(snapshot)
                    elif event.data.get("summary"):
                        messages.append(
                            {
                                "role": "system",
                                "content": "Summary of earlier conversation (compacted):\n"
                                + str(event.data["summary"]),
                            }
                        )
                continue
            if event.type == EventType.USER_MESSAGE:
                messages.append({"role": "user", "content": event.data.get("content", "")})
            elif event.type == EventType.ASSISTANT_MESSAGE:
                messages.append(self._assistant_message(engine, event.data))
            elif event.type == EventType.TOOL_RESULT:
                messages.extend(self._tool_result_messages(engine, event.data))
            elif event.type == EventType.ENVIRONMENT_INPUT:
                if self._is_screenshot(event.data) and event.id not in screenshot_ids:
                    continue  # 超出 max_images_count 的旧截图省略
                messages.append(self._environment_message(event.data))
        return messages

    # ---- 私有 ----
    def _latest_screenshot_ids(self) -> set[str]:
        """返回应保留的最近 max_images_count 张截图的 id 集合。"""
        screenshots = [
            e.id
            for e in self._event_stream.get_events()
            if e.type == EventType.ENVIRONMENT_INPUT and self._is_screenshot(e.data)
        ]
        if self.max_images_count <= 0:
            return set()
        return set(screenshots[-self.max_images_count :])

    @staticmethod
    def _is_screenshot(data: dict[str, Any]) -> bool:
        return data.get("type") == "screenshot"

    @staticmethod
    def _assistant_message(engine: ToolCallEngine, data: dict[str, Any]) -> dict[str, Any]:
        tool_calls: list[ToolCall] = []
        for tc in data.get("tool_calls", []):
            call = ToolCall(name=tc.get("name", ""), arguments=tc.get("arguments", {}))
            if tc.get("id"):
                call.id = tc["id"]
            tool_calls.append(call)
        parsed = ParsedModelResponse(
            content=data.get("content") or "",
            reasoning_content=data.get("reasoning_content"),
            tool_calls=tool_calls,
            finish_reason=data.get("finish_reason"),
        )
        return engine.build_historical_assistant_message(parsed)

    @staticmethod
    def _tool_result_messages(engine: ToolCallEngine, data: dict[str, Any]) -> list[dict[str, Any]]:
        result = ToolResult(
            tool_call_id=data.get("tool_call_id", ""),
            name=data.get("name", ""),
            result=data.get("result"),
            error=data.get("error"),
        )
        return engine.build_historical_tool_result_messages([result])

    @staticmethod
    def _environment_message(data: dict[str, Any]) -> dict[str, Any]:
        if data.get("type") == "screenshot":
            return {
                "role": "user",
                "content": [{"type": "image_url", "image_url": {"url": data.get("content", "")}}],
            }
        return {"role": "user", "content": data.get("content", "")}

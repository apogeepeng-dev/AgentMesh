"""Agent 事件模型（对应 tarko `agent-event-stream.ts`）。

事件流是 Runtime 的**唯一事实源**：前端渲染、记忆构建、持久化、回放、成本统计
都从同一事件流派生。本文件只定义契约（事件类型 + 数据模型），事件流实现见 `bus.py`（P2.2）。
"""

from __future__ import annotations

import time
import uuid
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class EventType(StrEnum):
    """17 种核心事件类型（对应 `AgentEventStream.CoreEventType`）。"""

    # 会话流
    USER_MESSAGE = "user_message"
    ASSISTANT_MESSAGE = "assistant_message"
    ASSISTANT_THINKING_MESSAGE = "assistant_thinking_message"
    # 实时流（可丢弃，通常不持久化）
    ASSISTANT_STREAMING_MESSAGE = "assistant_streaming_message"
    ASSISTANT_STREAMING_THINKING_MESSAGE = "assistant_streaming_thinking_message"
    ASSISTANT_STREAMING_TOOL_CALL = "assistant_streaming_tool_call"
    # 工具
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    # 生命周期 / 系统
    SYSTEM = "system"
    AGENT_RUN_START = "agent_run_start"
    AGENT_RUN_END = "agent_run_end"
    # 环境 / 规划
    ENVIRONMENT_INPUT = "environment_input"
    PLAN_START = "plan_start"
    PLAN_UPDATE = "plan_update"
    PLAN_FINISH = "plan_finish"
    # 最终输出
    FINAL_ANSWER = "final_answer"
    FINAL_ANSWER_STREAMING = "final_answer_streaming"


class BaseEvent(BaseModel):
    """所有事件的基类（对应 tarko `BaseEvent`）。"""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    type: EventType
    timestamp: float = Field(default_factory=time.time)
    data: dict[str, Any] = Field(default_factory=dict)


class ToolCall(BaseModel):
    """一次工具调用（对应 OpenAI `tool_calls` 中的一项）。"""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class PlanStep(BaseModel):
    """计划中的一个步骤（对应 tarko `PlanStep`）。"""

    content: str
    done: bool = False

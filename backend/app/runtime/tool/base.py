"""工具契约（对应 tarko `tool.ts` / `tool-manager.ts`）。"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

# 工具函数：接收 JSON 参数，异步返回结果
ToolFunction = Callable[..., Awaitable[Any]]


@dataclass
class Tool:
    """一个可被 Agent 调用的工具。

    对应 OpenAI function-calling 的 ``tool.function`` 结构；
    用 dataclass 而非 pydantic：`function` 是回调，无法被 pydantic 校验。
    """

    name: str
    description: str
    parameters: dict[str, Any]  # 参数的 JSON Schema
    function: ToolFunction
    requires_approval: bool = False  # 高危工具需人工审批（Phase 10 接入审批流）


class ToolCall(BaseModel):
    """一次工具调用（模型请求调用某个工具，对应 OpenAI `tool_calls` 中的一项）。"""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    """工具执行结果（成功或失败都封装为数据，不向上抛异常）。"""

    tool_call_id: str
    name: str
    result: Any = None
    error: str | None = None
    execution_time_ms: float | None = None

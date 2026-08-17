"""工具契约（对应 tarko `tool.ts`）。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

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

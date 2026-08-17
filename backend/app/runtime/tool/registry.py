"""工具注册表（ToolManager，对应 tarko `tool-manager.ts`）。"""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Any

from app.runtime.tool.base import Tool, ToolCall, ToolResult


class ToolManager:
    """维护工具注册表并执行工具。

    关键设计：工具执行**永不抛异常**——错误被捕获并转成 ``ToolResult.error``，
    这样 Agent 主循环不会因某个工具失败而崩溃，错误作为历史消息回传给模型让它自纠。
    """

    def __init__(self, tools: Iterable[Tool] = ()) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools:
            self.add_tool(tool)

    def add_tool(self, tool: Tool) -> None:
        """注册一个工具；重名直接报错（契约：工具名全局唯一）。"""
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool

    def get_tool(self, name: str) -> Tool | None:
        """按名取工具，不存在返回 None。"""
        return self._tools.get(name)

    def get_tools(self) -> list[Tool]:
        """返回全部工具。"""
        return list(self._tools.values())

    def get_tool_names(self) -> list[str]:
        """返回全部工具名（用于给模型构建 tool schema 列表）。"""
        return list(self._tools.keys())

    async def execute(self, tool_call: ToolCall) -> ToolResult:
        """执行一次工具调用，结果（含错误）统一封装为 ToolResult。"""
        tool = self._tools.get(tool_call.name)
        if tool is None:
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                error=f"Tool '{tool_call.name}' is not registered",
            )
        started = time.monotonic()
        try:
            result: Any = await tool.function(**tool_call.arguments)
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                result=result,
                execution_time_ms=(time.monotonic() - started) * 1000,
            )
        except Exception as exc:  # 工具错误是数据，不是异常
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                error=str(exc),
                execution_time_ms=(time.monotonic() - started) * 1000,
            )

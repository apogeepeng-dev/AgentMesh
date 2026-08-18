"""工具注册表（ToolManager，对应 tarko `tool-manager.ts`）。"""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Any

from app.runtime.tool.base import Tool, ToolCall, ToolResult


class ToolManager:
    """维护工具注册表并执行工具。

    关键设计：
    - 工具执行**永不抛异常**——错误被捕获并转成 ``ToolResult.error``，
      这样 Agent 主循环不会因某个工具失败而崩溃，错误作为历史消息回传给模型让它自纠。
    - 白名单（allowlist）在"发现"层过滤：``get_tools()`` 只返回允许的工具，
      模型根本看不到、也调不到未授权工具。
    - 高危工具标记 ``requires_approval``（Phase 10 接人工审批流）。
    """

    def __init__(
        self, tools: Iterable[Tool] = (), allowlist: Iterable[str] | None = None
    ) -> None:
        self._tools: dict[str, Tool] = {}
        self._allowlist: frozenset[str] | None = (
            frozenset(allowlist) if allowlist is not None else None
        )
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
        """返回全部（白名单内的）工具。"""
        tools = list(self._tools.values())
        if self._allowlist is not None:
            tools = [t for t in tools if t.name in self._allowlist]
        return tools

    def get_tool_names(self) -> list[str]:
        """返回全部（白名单内的）工具名（用于给模型构建 tool schema 列表）。"""
        return [t.name for t in self.get_tools()]

    def requires_approval(self, name: str) -> bool:
        """某工具是否为高危（需人工审批）。"""
        tool = self._tools.get(name)
        return tool.requires_approval if tool is not None else False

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

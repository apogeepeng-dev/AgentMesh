"""Stdio transport 的 MCPClient 实现（封装官方 mcp Python SDK）。

这是 MCPClient 契约的第一个真实实现：通过 stdio 拉起一个 MCP server 子进程，
用官方 SDK 完成 list_tools / call_tool。SSE/HTTP transport 后续按需加。
"""

from __future__ import annotations

from contextlib import AsyncExitStack
from typing import Any, cast

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult

from app.runtime.tool.mcp_client import MCPClient, MCPTool


def _extract_text(result: CallToolResult) -> str:
    """从 CallToolResult 的 content 里提取文本。"""
    parts: list[str] = []
    for block in result.content:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)


class StdioMCPClient(MCPClient):
    """通过 stdio 连接一个 MCP server 子进程。"""

    def __init__(self, command: str, args: list[str]) -> None:
        self._params = StdioServerParameters(command=command, args=args)
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def _ensure_session(self) -> ClientSession:
        if self._session is None:
            stack = AsyncExitStack()
            read, write = await stack.enter_async_context(stdio_client(self._params))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self._stack = stack
            self._session = session
        return self._session

    async def list_tools(self) -> list[MCPTool]:
        session = await self._ensure_session()
        result = await session.list_tools()
        return [
            MCPTool(
                name=t.name,
                description=t.description or "",
                parameters=t.input_schema or {},
            )
            for t in result.tools
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        session = await self._ensure_session()
        result = cast(CallToolResult, await session.call_tool(name, arguments))
        if result.is_error:
            raise RuntimeError(_extract_text(result))
        return _extract_text(result)

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
            self._session = None

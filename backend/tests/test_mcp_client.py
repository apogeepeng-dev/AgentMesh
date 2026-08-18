"""MCP 客户端契约 + 工具转换单测：mock MCP client 发现/调用/转换。"""

from __future__ import annotations

from typing import Any

from app.runtime.tool.base import ToolCall
from app.runtime.tool.mcp_client import MCPClient, MCPTool, mcp_tools_to_runtime_tools
from app.runtime.tool.registry import ToolManager


class MockMCPClient(MCPClient):
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def list_tools(self) -> list[MCPTool]:
        return [
            MCPTool(name="add", description="加法", parameters={"type": "object"}),
            MCPTool(name="echo", description="回声", parameters={"type": "object"}),
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.calls.append((name, arguments))
        if name == "add":
            return arguments["a"] + arguments["b"]
        return arguments.get("text", "")

    async def close(self) -> None:
        return None


async def test_mcp_tools_to_runtime_tools() -> None:
    client = MockMCPClient()
    tools = await mcp_tools_to_runtime_tools(client)
    assert [t.name for t in tools] == ["add", "echo"]


async def test_mcp_tool_registered_and_executed() -> None:
    client = MockMCPClient()
    tools = await mcp_tools_to_runtime_tools(client)
    manager = ToolManager(tools)

    result = await manager.execute(ToolCall(name="add", arguments={"a": 1, "b": 2}))

    assert result.error is None
    assert result.result == 3
    assert client.calls == [("add", {"a": 1, "b": 2})]

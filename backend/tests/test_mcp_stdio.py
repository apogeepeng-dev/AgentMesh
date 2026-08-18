"""StdioMCPClient 集成测试：真实拉起内置 echo server，发现 + 调用工具。"""

from __future__ import annotations

import sys
from pathlib import Path

from app.runtime.tool.mcp_stdio import StdioMCPClient

_SERVER_PATH = Path(__file__).resolve().parents[2] / "mcp-servers" / "echo_server.py"


async def test_stdio_mcp_client_discovers_and_calls() -> None:
    client = StdioMCPClient(command=sys.executable, args=[str(_SERVER_PATH)])
    try:
        tools = await client.list_tools()
        assert [t.name for t in tools] == ["echo"]

        result = await client.call_tool("echo", {"text": "hello mcp"})
        assert result == "hello mcp"
    finally:
        await client.close()

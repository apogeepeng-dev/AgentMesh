"""内置 MCP server 示例：echo（Phase 5 MVP）。

后续按 §9.4 扩展 search/browser/filesystem/commands/comfyui/database。
通过 stdio 运行：本脚本被 MCP 客户端作为子进程拉起。
"""

from mcp.server.mcpserver import MCPServer

server = MCPServer(name="echo-server", version="0.1.0")


@server.tool()
def echo(text: str) -> str:
    """回显输入文本。"""
    return text


if __name__ == "__main__":
    server.run(transport="stdio")

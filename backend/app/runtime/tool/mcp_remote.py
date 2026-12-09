"""远程 MCP transport：SSE 与 Streamable HTTP。

stdio 适合本地子进程，但主流 Agent（Claude Code / Qoder 等）还需要接远程
MCP server（SaaS 工具、团队内部服务）。这里把官方 SDK 的两种远程 transport
封装成与 :class:`~app.runtime.tool.mcp_stdio.StdioMCPClient` 相同的契约，
上层 ``MCPManager`` 不需要知道连接细节。

**为什么单独一个文件**：``mcp`` SDK 的远程 transport 依赖可选组件
（httpx2、SSE 解析），把导入放在方法内部，保证只用 stdio 的环境也能启动。
"""

from __future__ import annotations

from contextlib import AsyncExitStack
from typing import Any, Literal, cast

from mcp import ClientSession
from mcp.types import CallToolResult

from app.runtime.tool.mcp_client import MCPClient, MCPTool, extract_text

RemoteTransport = Literal["sse", "http"]


class RemoteMCPClient(MCPClient):
    """通过 SSE 或 Streamable HTTP 连接一个远程 MCP server。"""

    def __init__(
        self,
        url: str,
        *,
        transport: RemoteTransport = "http",
        headers: dict[str, str] | None = None,
        timeout: float = 30.0,
        sse_read_timeout: float = 300.0,
    ) -> None:
        self.url = url
        self.transport = transport
        self.headers = headers or {}
        self.timeout = timeout
        self.sse_read_timeout = sse_read_timeout
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def _ensure_session(self) -> ClientSession:
        if self._session is not None:
            return self._session

        stack = AsyncExitStack()
        try:
            if self.transport == "sse":
                from mcp.client.sse import sse_client

                read, write = await stack.enter_async_context(
                    sse_client(
                        self.url,
                        headers=self.headers or None,
                        timeout=self.timeout,
                        sse_read_timeout=self.sse_read_timeout,
                    )
                )
            elif self.transport == "http":
                # SDK 2.x：streamable_http_client 接收一个预配置的 httpx2 client；
                # 我们显式创建并交给 exit stack 管理，确保连接被关闭。
                import httpx2
                from mcp.client.streamable_http import (
                    create_mcp_http_client,
                    streamable_http_client,
                )

                http_client = create_mcp_http_client(
                    headers=self.headers or None,
                    timeout=httpx2.Timeout(self.timeout),
                )
                await stack.enter_async_context(http_client)
                read, write = await stack.enter_async_context(
                    streamable_http_client(self.url, http_client=http_client)
                )
            else:  # pragma: no cover - 配置校验会先拦住
                raise ValueError(f"不支持的 MCP transport: {self.transport}")

            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
        except BaseException:
            await stack.aclose()
            raise

        self._stack = stack
        self._session = session
        return session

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
            raise RuntimeError(extract_text(result))
        return extract_text(result)

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
            self._session = None

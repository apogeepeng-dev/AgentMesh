"""MCP 客户端契约 + 工具转换（对应 PROJECT_PLAN §9.2 MCPClient）。

MCPClient 抽象把"多 transport（stdio/SSE/HTTP）"统一成一个接口：
发现工具（list_tools）+ 调用工具（call_tool）。具体 transport 由实现决定。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.runtime.tool.base import Tool, ToolFunction


@dataclass
class MCPTool:
    """MCP server 暴露的一个工具（发现阶段的原始元数据）。"""

    name: str
    description: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)  # 参数的 JSON Schema


def extract_text(result: Any) -> str:
    """从 MCP ``CallToolResult.content`` 里提取文本。

    MCP 允许一个调用返回多个内容块（文本/图片/资源）。Runtime 的 Tool 目前
    只消费文本结果，因此把文本块拼起来；非文本块（图片等）暂不进入历史，
    避免不同模型对多模态工具结果的支持差异把任务打挂。
    """
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)


class MCPClient(ABC):
    """MCP 客户端契约：连接一个 MCP server，发现 + 调用工具。"""

    @abstractmethod
    async def list_tools(self) -> list[MCPTool]:
        """发现 server 暴露的工具。"""

    @abstractmethod
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """调用一个工具，返回结果。"""

    @abstractmethod
    async def close(self) -> None:
        """释放连接。"""


def _wrap_call(client: MCPClient, name: str) -> ToolFunction:
    """把一个 MCP 工具的 call_tool 封装成 Runtime 的 ToolFunction。"""

    async def fn(**kwargs: Any) -> Any:
        return await client.call_tool(name, kwargs)

    return fn


async def mcp_tools_to_runtime_tools(client: MCPClient) -> list[Tool]:
    """把 MCP server 的工具转换成 Runtime 的 Tool（可注册进 ToolManager）。"""
    tools: list[Tool] = []
    for mt in await client.list_tools():
        tools.append(
            Tool(
                name=mt.name,
                description=mt.description,
                parameters=mt.parameters,
                function=_wrap_call(client, mt.name),
            )
        )
    return tools

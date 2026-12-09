"""MCP 管理路由：server 状态、工具列表、手动重连。

对标 Claude Code 的 ``/mcp`` 面板与 Qoder 的 MCP 接入页：用户需要能看到
“接了哪些 server、连上没有、有哪些工具、哪些工具需要审批”，而不是只能
在日志里猜。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_mcp_manager
from app.runtime.tool.mcp_manager import MCPManager

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


@router.get("/servers")
async def list_mcp_servers(
    manager: Annotated[MCPManager, Depends(get_mcp_manager)],
) -> list[dict]:
    """列出 MCP server 连接状态（含连接失败原因）。"""
    await manager.ensure_started()
    return manager.status_snapshot()


@router.post("/refresh")
async def refresh_mcp_servers(
    manager: Annotated[MCPManager, Depends(get_mcp_manager)],
) -> list[dict]:
    """重新连接全部 MCP server，返回最新状态。

    用于远程 server 重启、配置热更新（需重启进程才会重读配置文件）后的手动重连。
    """
    await manager.refresh()
    return manager.status_snapshot()


@router.get("/servers/{name}/tools")
async def list_mcp_server_tools(
    name: str,
    manager: Annotated[MCPManager, Depends(get_mcp_manager)],
) -> dict:
    """列出某个 MCP server 暴露的工具（含是否需要人工审批）。"""
    await manager.ensure_started()
    status = next((item for item in manager.status_snapshot() if item["name"] == name), None)
    if status is None:
        raise HTTPException(status_code=404, detail="MCP server 未配置")

    tools = manager.tools_snapshot()
    items = []
    for public_name in manager.server_tools(name):
        tool = tools.get(public_name)
        if tool is None:
            continue
        items.append(
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
                "requires_approval": tool.requires_approval,
            }
        )
    return {
        "server": name,
        "connected": status["connected"],
        "error": status["error"],
        "tools": items,
    }

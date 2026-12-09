"""MCP 产品化测试：配置解析、工具发现、命名、权限、失败隔离、真实 stdio。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from app.dao.factory import InMemoryDAOFactory
from app.runtime.tool.mcp_client import MCPClient, MCPTool
from app.runtime.tool.mcp_manager import (
    MCPManager,
    MCPServerConfig,
    load_mcp_configs,
    mcp_tool_name,
)
from app.services.agent_service import AgentService

_ECHO_SERVER = Path(__file__).resolve().parents[2] / "mcp-servers" / "echo_server.py"


class FakeMCPClient(MCPClient):
    def __init__(self, config: MCPServerConfig, *, fail: bool = False) -> None:
        self.config = config
        self.fail = fail
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.closed = False

    async def list_tools(self) -> list[MCPTool]:
        if self.fail:
            raise RuntimeError("boom")
        return [
            MCPTool(
                name="echo",
                description="回显",
                parameters={
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
            ),
            MCPTool(name="danger", description="危险操作", parameters={"type": "object"}),
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.calls.append((name, arguments))
        return f"{name}:{arguments.get('text', '')}"

    async def close(self) -> None:
        self.closed = True


def test_load_claude_code_style_config(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MCP_ECHO_CMD", sys.executable)
    config_path = tmp_path / ".mcp.json"
    config_path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "echo": {
                        "command": "${MCP_ECHO_CMD}",
                        "args": [str(_ECHO_SERVER)],
                    },
                    "remote": {
                        "type": "http",
                        "url": "https://example.com/mcp",
                        "headers": {"Authorization": "Bearer ${MCP_TOKEN}"},
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MCP_TOKEN", "secret-token")

    configs = load_mcp_configs(path=str(config_path))
    assert [c.name for c in configs] == ["echo", "remote"]
    assert configs[0].command == sys.executable
    assert configs[0].transport == "stdio"
    assert configs[1].transport == "http"
    assert configs[1].headers["Authorization"] == "Bearer secret-token"


def test_load_inline_config_and_reject_duplicate_names() -> None:
    configs = load_mcp_configs(
        inline=json.dumps(
            [{"name": "a", "command": "python", "args": ["x.py"]}]
        )
    )
    assert configs[0].name == "a"

    try:
        load_mcp_configs(
            inline=json.dumps(
                [
                    {"name": "a", "command": "python"},
                    {"name": "a", "command": "python"},
                ]
            )
        )
    except ValueError as exc:
        assert "重复" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("重复 server 名应报错")


async def test_discovery_filters_and_approval() -> None:
    config = MCPServerConfig(
        name="demo",
        command="python",
        tool_denylist=("danger",),
        require_approval=("dang*",),
    )
    manager = MCPManager([config], client_factory=lambda cfg: FakeMCPClient(cfg))
    await manager.ensure_started()

    tools = manager.tools_snapshot()
    assert "mcp__demo__echo" in tools
    assert "mcp__demo__danger" not in tools
    assert tools["mcp__demo__echo"].requires_approval is False

    result = await tools["mcp__demo__echo"].function(text="hi")
    assert result == "echo:hi"
    await manager.close()


async def test_remote_tools_require_approval_by_default() -> None:
    config = MCPServerConfig(name="remote", transport="http", url="https://example.com/mcp")
    manager = MCPManager([config], client_factory=lambda cfg: FakeMCPClient(cfg))
    await manager.ensure_started()
    assert manager.tools_snapshot()["mcp__remote__echo"].requires_approval is True
    await manager.close()


async def test_failed_server_does_not_break_others() -> None:
    ok = MCPServerConfig(name="ok", command="python")
    bad = MCPServerConfig(name="bad", command="python")
    manager = MCPManager(
        [ok, bad],
        client_factory=lambda cfg: FakeMCPClient(cfg, fail=cfg.name == "bad"),
    )
    await manager.ensure_started()

    status = {item["name"]: item for item in manager.status_snapshot()}
    assert status["ok"]["connected"] is True
    assert status["bad"]["connected"] is False
    assert "boom" in status["bad"]["error"]
    assert "mcp__ok__echo" in manager.tools_snapshot()
    await manager.close()


async def test_tool_name_prefix_and_collision() -> None:
    assert mcp_tool_name("my server", "read file") == "mcp__my_server__read_file"
    config = MCPServerConfig(name="s", command="python")
    manager = MCPManager([config], client_factory=lambda cfg: FakeMCPClient(cfg))
    await manager.ensure_started()
    names = list(manager.tools_snapshot())
    assert names == ["mcp__s__echo", "mcp__s__danger"]
    await manager.close()


async def test_agent_service_exposes_mcp_tools() -> None:
    config = MCPServerConfig(name="demo", command="python")
    manager = MCPManager([config], client_factory=lambda cfg: FakeMCPClient(cfg))
    await manager.ensure_started()

    service = AgentService(InMemoryDAOFactory(), mcp_manager=manager)
    tool_names = set(service._tool_map())
    assert "mcp__demo__echo" in tool_names
    assert "mcp" in service.capabilities()
    await manager.close()


async def test_real_stdio_manager_discovers_and_calls_echo() -> None:
    manager = MCPManager(
        [MCPServerConfig(name="echo", command=sys.executable, args=[str(_ECHO_SERVER)])]
    )
    try:
        await manager.ensure_started()
        assert manager.status_snapshot()[0]["connected"] is True
        tool = manager.tools_snapshot()["mcp__echo__echo"]
        assert await tool.function(text="hello") == "hello"
    finally:
        await manager.close()

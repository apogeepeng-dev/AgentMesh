"""新增能力的 API 冒烟测试：MCP 状态、Skill 目录、长期记忆。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from app.api.deps import get_mcp_manager, get_memory_service, get_skill_catalog
from app.main import app
from app.runtime.memory.long_term import InMemoryMemoryStore, MemoryService
from app.runtime.skill.loader import SkillCatalog
from app.runtime.tool.mcp_client import MCPClient, MCPTool
from app.runtime.tool.mcp_manager import MCPManager, MCPServerConfig


class _FakeMCPClient(MCPClient):
    def __init__(self, config: MCPServerConfig) -> None:
        self.config = config

    async def list_tools(self) -> list[MCPTool]:
        return [MCPTool(name="echo", description="回显", parameters={"type": "object"})]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        return "ok"

    async def close(self) -> None:
        return None


@pytest.fixture
async def client():
    app.dependency_overrides.clear()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http_client:
        yield http_client
    app.dependency_overrides.clear()


async def test_mcp_api_lists_servers_and_tools(client: httpx.AsyncClient) -> None:
    manager = MCPManager(
        [MCPServerConfig(name="demo", command="python")],
        client_factory=lambda cfg: _FakeMCPClient(cfg),
    )
    await manager.ensure_started()
    app.dependency_overrides[get_mcp_manager] = lambda: manager

    servers = (await client.get("/api/mcp/servers")).json()
    assert servers[0]["name"] == "demo"
    assert servers[0]["connected"] is True

    tools = (await client.get("/api/mcp/servers/demo/tools")).json()
    assert tools["tools"][0]["name"] == "mcp__demo__echo"
    await manager.close()


async def test_skills_api_lists_and_reads(client: httpx.AsyncClient, tmp_path: Path) -> None:
    directory = tmp_path / "research"
    directory.mkdir()
    (directory / "SKILL.md").write_text(
        "---\n"
        "name: research\n"
        "description: 检索资料\n"
        "allowed-tools: [knowledge_search]\n"
        "---\n\n"
        "先检索再回答。",
        encoding="utf-8",
    )
    catalog = SkillCatalog.from_directory(tmp_path)
    app.dependency_overrides[get_skill_catalog] = lambda: catalog

    listed = (await client.get("/api/skills")).json()
    assert listed[0]["name"] == "research"

    detail = (await client.get("/api/skills/research")).json()
    assert "先检索再回答" in detail["instructions"]
    assert detail["allowed_tools"] == ["knowledge_search"]


async def test_memories_api_roundtrip(client: httpx.AsyncClient) -> None:
    service = MemoryService(InMemoryMemoryStore())
    app.dependency_overrides[get_memory_service] = lambda: service

    created = await client.post(
        "/api/memories",
        json={"content": "用户偏好中文", "scope": "global", "tags": ["preference"]},
    )
    assert created.status_code == 201
    memory_id = created.json()["id"]

    listed = (await client.get("/api/memories?scope=global")).json()
    assert listed[0]["content"] == "用户偏好中文"

    deleted = await client.delete(f"/api/memories/{memory_id}")
    assert deleted.status_code == 200
    assert (await client.get("/api/memories?scope=global")).json() == []

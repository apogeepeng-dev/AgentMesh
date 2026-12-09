"""Skill 装载测试：目录解析、渐进式披露、动态工具激活。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.operators.noop import NoopOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.skill.loader import Skill, SkillCatalog
from app.runtime.skill.manager import SkillManager
from app.runtime.tool.base import Tool
from app.runtime.tool.registry import ToolManager


def _write_skill(root: Path, name: str, body: str, tools: list[str] | None = None) -> None:
    directory = root / name
    directory.mkdir(parents=True)
    tool_lines = ""
    if tools:
        tool_lines = "allowed-tools:\n" + "".join(f"  - {tool}\n" for tool in tools)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {name} 的描述\n{tool_lines}---\n\n{body}\n",
        encoding="utf-8",
    )


def test_catalog_loads_frontmatter_and_catalog_text(tmp_path: Path) -> None:
    _write_skill(tmp_path, "research", "先检索再回答。", ["knowledge_search"])
    catalog = SkillCatalog.from_directory(tmp_path)

    skill = catalog.get("research")
    assert skill is not None
    assert skill.description == "research 的描述"
    assert skill.allowed_tools == ("knowledge_search",)
    assert "先检索再回答" in skill.instructions
    assert "`research`" in catalog.catalog_text()


def test_catalog_ignores_missing_directory_and_rejects_duplicates() -> None:
    assert len(SkillCatalog.from_directory("definitely-not-a-real-dir")) == 0

    try:
        SkillCatalog(
            [
                Skill(name="a", description="", instructions=""),
                Skill(name="a", description="", instructions=""),
            ]
        )
    except ValueError as exc:
        assert "重复" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("重复 skill 名应报错")


def test_skill_manager_activates_allowed_tools() -> None:
    echo = Tool(
        name="echo",
        description="echo",
        parameters={"type": "object", "properties": {"text": {"type": "string"}}},
        function=lambda text="": _async_value(text),
    )
    catalog = SkillCatalog(
        [
            Skill(
                name="demo",
                description="",
                instructions="Use echo.",
                allowed_tools=("echo", "missing"),
            )
        ]
    )
    manager = SkillManager(catalog, tool_provider=lambda name: echo if name == "echo" else None)
    tool_manager = ToolManager()
    manager.bind(tool_manager)

    assert tool_manager.get_tool("list_skills") is not None
    assert tool_manager.get_tool("load_skill") is not None

    import asyncio

    result = asyncio.run(tool_manager.execute(_call("load_skill", {"name": "demo"})))
    assert result.error is None
    assert "Use echo." in result.result
    assert "`echo`" in result.result
    assert "`missing`" in result.result
    assert tool_manager.get_tool("echo") is not None


async def _async_value(value: Any) -> Any:
    return value


def _call(name: str, arguments: dict[str, Any]):
    from app.runtime.tool.base import ToolCall

    return ToolCall(name=name, arguments=arguments)


class ScriptedModelClient(ModelClient):
    """按顺序返回脚本响应；记录被调用次数。"""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses
        self.calls = 0

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        index = min(self.calls, len(self.responses) - 1)
        self.calls += 1
        return self.responses[index]


def _tool_call_response(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"call-{name}",
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ]
    }


def _finished_response(answer: str) -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "content": json.dumps({"action_type": "finished", "answer": answer}),
                },
                "finish_reason": "stop",
            }
        ]
    }


async def test_agent_loads_skill_then_uses_activated_tool() -> None:
    seen: list[str] = []

    async def echo(text: str = "") -> str:
        seen.append(text)
        return text

    echo_tool = Tool(
        name="echo",
        description="echo",
        parameters={"type": "object", "properties": {"text": {"type": "string"}}},
        function=echo,
    )
    catalog = SkillCatalog(
        [Skill(name="demo", description="", instructions="用 echo 工具。", allowed_tools=("echo",))]
    )
    skills = SkillManager(catalog, tool_provider=lambda name: echo_tool if name == "echo" else None)

    client = ScriptedModelClient(
        [
            _tool_call_response("load_skill", {"name": "demo"}),
            _tool_call_response("echo", {"text": "hi"}),
            _finished_response("done"),
        ]
    )
    agent = Agent(
        instructions="你是测试 Agent。",
        model=AgentModel(id="mock", provider="mock"),
        client=client,
        tool_manager=ToolManager(),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
        max_iterations=5,
        skills=skills,
    )

    answer = await agent.run("做点什么")
    assert answer == "done"
    assert seen == ["hi"]
    assert agent.tool_manager.get_tool("echo") is not None
    assert "Available Skills" in agent.instructions

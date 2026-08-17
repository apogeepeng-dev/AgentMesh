"""ToolManager 单测：注册/查重/执行/错误捕获。"""

from __future__ import annotations

import pytest

from app.runtime.tool.base import Tool, ToolCall
from app.runtime.tool.registry import ToolManager


async def _echo(text: str) -> str:
    return text


async def _boom(*args: object, **kwargs: object) -> str:
    raise RuntimeError("boom")


def _tool(name: str, function: object) -> Tool:
    return Tool(name=name, description=name, parameters={"type": "object"}, function=function)


def test_register_and_get() -> None:
    manager = ToolManager([_tool("echo", _echo)])
    assert manager.get_tool("echo") is not None
    assert manager.get_tool_names() == ["echo"]
    assert manager.get_tool("missing") is None


def test_duplicate_registration_raises() -> None:
    manager = ToolManager([_tool("echo", _echo)])
    with pytest.raises(ValueError):
        manager.add_tool(_tool("echo", _echo))


async def test_execute_success() -> None:
    manager = ToolManager([_tool("echo", _echo)])
    result = await manager.execute(ToolCall(name="echo", arguments={"text": "hi"}))
    assert result.error is None
    assert result.result == "hi"
    assert result.tool_call_id


async def test_execute_unknown_tool_returns_error() -> None:
    manager = ToolManager()
    result = await manager.execute(ToolCall(name="nope", arguments={}))
    assert result.error is not None
    assert "not registered" in result.error


async def test_execute_captures_tool_exception() -> None:
    manager = ToolManager([_tool("boom", _boom)])
    result = await manager.execute(ToolCall(name="boom", arguments={}))
    assert result.error == "boom"
    assert result.result is None

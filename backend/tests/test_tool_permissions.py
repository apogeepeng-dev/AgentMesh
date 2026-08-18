"""ToolManager 权限/白名单/requires_approval 单测。"""

from __future__ import annotations

from typing import Any

from app.runtime.tool.base import Tool
from app.runtime.tool.registry import ToolManager


async def _noop(**kwargs: Any) -> Any:
    return None


def _make_tool(name: str, requires_approval: bool = False) -> Tool:
    return Tool(
        name=name,
        description=f"工具 {name}",
        parameters={"type": "object"},
        function=_noop,
        requires_approval=requires_approval,
    )


def test_no_allowlist_returns_all() -> None:
    manager = ToolManager([_make_tool("a"), _make_tool("b")])
    assert manager.get_tool_names() == ["a", "b"]


def test_allowlist_filters_tools() -> None:
    manager = ToolManager(
        [_make_tool("safe"), _make_tool("dangerous", requires_approval=True)],
        allowlist=["safe"],
    )
    assert manager.get_tool_names() == ["safe"]
    # 白名单外的工具在 get_tools 里不可见，但仍在注册表中
    assert manager.get_tool("dangerous") is not None


def test_requires_approval_flag() -> None:
    manager = ToolManager([_make_tool("delete", requires_approval=True)])
    assert manager.requires_approval("delete") is True
    assert manager.requires_approval("missing") is False

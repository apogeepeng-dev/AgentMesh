"""Skill 运行时：把目录里的 skill 变成 Agent 可调用的工具。

两个工具构成渐进式披露：

- ``list_skills``：返回目录（name + description），模型可以先看有什么；
- ``load_skill``：返回完整指令，并把 ``allowed-tools`` 挂进当前 Agent。

为什么不在 Agent 启动时把所有 skill 的完整指令都塞进 system prompt：
skill 一多，prompt 会线性膨胀，而且大部分任务用不到。只放目录、按需装载
是 Claude Code Skills 的核心取舍，这里沿用。
"""

from __future__ import annotations

import json
from collections.abc import Callable

from app.runtime.skill.loader import Skill, SkillCatalog
from app.runtime.tool.base import Tool
from app.runtime.tool.registry import ToolManager

ToolProvider = Callable[[str], Tool | None]


class SkillManager:
    """绑定到单个 Agent 的 skill 会话。

    每个 Agent 一个实例：装载状态、已激活工具都只影响这个 Agent，不会串到
    其他节点或其他任务。
    """

    def __init__(
        self,
        catalog: SkillCatalog,
        *,
        tool_provider: ToolProvider | None = None,
    ) -> None:
        self.catalog = catalog
        self._tool_provider = tool_provider
        self._tool_manager: ToolManager | None = None
        self._activated: set[str] = set()

    # ---- 绑定 ----
    def bind(self, tool_manager: ToolManager) -> None:
        """把 skill 工具注册进 Agent 的 ToolManager。"""
        self._tool_manager = tool_manager
        for tool in self.tools():
            if tool_manager.get_tool(tool.name) is None:
                tool_manager.add_tool(tool)

    def tools(self) -> list[Tool]:
        if not self.catalog:
            return []

        async def list_skills() -> str:  # 让模型“先看有什么”
            payload = [
                {
                    "name": skill.name,
                    "description": skill.description,
                    "allowed_tools": list(skill.allowed_tools),
                }
                for skill in self.catalog.all()
            ]
            return json.dumps(payload, ensure_ascii=False)

        async def load_skill(name: str) -> str:  # 让模型“按需装载一个”
            return self.activate(name)

        return [
            Tool(
                name="list_skills",
                description="列出当前可用的 skill（名称、描述、需要的工具）。",
                parameters={"type": "object", "properties": {}},
                function=list_skills,
            ),
            Tool(
                name="load_skill",
                description=(
                    "装载一个 skill 的完整指令，并激活它声明的工具。"
                    "当用户请求匹配某个 skill 时，先调用本工具再执行。"
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "skill 名称",
                            "enum": [skill.name for skill in self.catalog.all()],
                        }
                    },
                    "required": ["name"],
                },
                function=load_skill,
            ),
        ]

    # ---- 装载 ----
    def activate(self, name: str) -> str:
        skill = self.catalog.get(name)
        if skill is None:
            available = ", ".join(s.name for s in self.catalog.all()) or "（无）"
            raise ValueError(f"未知 skill: {name}。可用 skill: {available}")

        if self._tool_manager is None:
            raise RuntimeError("SkillManager 尚未绑定 ToolManager")

        if name in self._activated:
            return self._render(skill, activated=[], missing=[])

        self._activated.add(name)
        activated: list[str] = []
        missing: list[str] = []
        for tool_name in skill.allowed_tools:
            if self._tool_manager.get_tool(tool_name) is not None:
                # 已经在 Agent 的工具集里（例如 knowledge_search），无需重复添加
                activated.append(tool_name)
                continue
            tool = self._tool_provider(tool_name) if self._tool_provider else None
            if tool is None:
                missing.append(tool_name)
                continue
            self._tool_manager.add_tool(tool)
            activated.append(tool_name)

        return self._render(skill, activated=activated, missing=missing)

    @staticmethod
    def _render(skill: Skill, *, activated: list[str], missing: list[str]) -> str:
        parts = [
            f"# Skill: {skill.name}",
            skill.instructions.strip() or "（该 skill 没有正文指令）",
        ]
        if activated:
            parts.append(
                "\nActivated tools (available from the next turn): "
                + ", ".join(f"`{name}`" for name in activated)
            )
        if missing:
            parts.append(
                "\nUnavailable tools declared by this skill: "
                + ", ".join(f"`{name}`" for name in missing)
                + "。请用现有工具完成任务，或向用户说明缺少的能力。"
            )
        return "\n".join(parts)

    @property
    def activated(self) -> set[str]:
        return set(self._activated)

"""Skill 目录路由：前端/调试面板可以查看当前装载了哪些 skill。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_skill_catalog
from app.runtime.skill.loader import SkillCatalog

router = APIRouter(prefix="/api/skills", tags=["skills"])


@router.get("")
async def list_skills(
    catalog: Annotated[SkillCatalog | None, Depends(get_skill_catalog)],
) -> list[dict]:
    """列出可用 skill（只含目录信息，不含完整指令）。"""
    if catalog is None:
        return []
    return [
        {
            "name": skill.name,
            "description": skill.description,
            "allowed_tools": list(skill.allowed_tools),
        }
        for skill in catalog.all()
    ]


@router.get("/{name}")
async def get_skill(
    name: str,
    catalog: Annotated[SkillCatalog | None, Depends(get_skill_catalog)],
) -> dict:
    """查看某个 skill 的完整指令（调试/预览用）。"""
    skill = catalog.get(name) if catalog is not None else None
    if skill is None:
        raise HTTPException(status_code=404, detail="skill 不存在")
    return {
        "name": skill.name,
        "description": skill.description,
        "instructions": skill.instructions,
        "allowed_tools": list(skill.allowed_tools),
        "metadata": skill.metadata,
    }

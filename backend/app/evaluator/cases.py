"""评估集（对应 PROJECT_PLAN §26）。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class EvalCase:
    """一条评测用例。"""

    id: str
    category: str  # "qa" | "image" | "web"
    goal: str


# MVP 评估集（§26 完整为 图像 10 / 网页 5 / 问答 10，此处先各 2 条）
CASES: list[EvalCase] = [
    EvalCase(id="qa-1", category="qa", goal="什么是 AgentMesh？"),
    EvalCase(id="qa-2", category="qa", goal="解释一下多智能体协作"),
    EvalCase(id="image-1", category="image", goal="生成一张猫的图片"),
    EvalCase(id="image-2", category="image", goal="生成赛博朋克风格的城市"),
    EvalCase(id="web-1", category="web", goal="搜索最近的天气"),
    EvalCase(id="web-2", category="web", goal="查一下 AgentMesh 的文档"),
]


def load_cases() -> list[EvalCase]:
    """返回内置评估集。"""
    return list(CASES)

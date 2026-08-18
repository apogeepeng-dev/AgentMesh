"""LangGraph 工作流状态（对应 PROJECT_PLAN §6.2）。

MVP 用字符串承载各 agent 结果；Phase 6/7/8 换成结构化类型
（VisionResult / ImageResult / CriticResult / FinalResult）。
"""

from __future__ import annotations

from typing import TypedDict


class WorkflowState(TypedDict, total=False):
    """多 Agent 编排的共享状态（跨节点传递）。

    ``total=False`` 表示所有字段可选：初始状态只给 ``goal``，
    其余字段由各节点逐步填充。
    """

    goal: str  # 任务目标（文本）
    plan: list[str]  # planner 拆解的子任务（MVP：字符串列表）
    retry_count: int  # critic 判失败（refine）的次数
    planner_result: str  # planner 输出
    research_result: str  # research 输出
    vision_result: str  # vision 输出
    image_result: str  # image 输出
    critic_result: str  # critic 输出（"pass" / "reject"）
    final_result: str  # 最终结果

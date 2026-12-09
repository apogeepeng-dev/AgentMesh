"""多 Agent 编排的共享状态（对应 PROJECT_PLAN §6.2）。

设计原则：state 只放**跨节点需要传递的数据**，不放过程性事件（过程在事件流里）。
改动说明（D 迭代）：
- 增加 ``plan_steps`` / ``step_index``：计划驱动路由需要"待执行队列"；
- 增加 ``critic_passed`` / ``critic_score`` / ``critic_suggestions``：
  原实现把 critic 的整段原始输出丢给路由判断（``== "pass"``），与 critic agent
  要求输出 JSON 的契约不一致，导致 refine 永远命中——已改为结构化字段；
- 增加 ``image_bytes``：critic 必须能看到上一步生成的图，否则"评审"是空评审。
"""

from __future__ import annotations

from typing import TypedDict


# 是整张图共享的"数据总线"，用 Python 的 TypedDict 定义，所有节点读它
class WorkflowState(TypedDict, total=False):
    """多 Agent 编排的共享状态（跨节点传递）。

    ``total=False`` 表示所有字段可选：初始状态只给 ``goal``，
    其余字段由各节点逐步填充。
    """

    goal: str  # 任务目标（文本）

    # ---- 计划（planner 产出，路由消费）----
    plan_steps: list[str]  # 待执行的步骤队列（已按能力裁剪）
    step_index: int  # 当前执行到第几步
    plan_reason: str  # planner 给出的理由（可观测/可归因）
    plan_degraded: bool  # planner 输出无法解析、已退回关键词规则
    dropped_steps: list[str]  # 因能力不可用被裁掉的步骤（如实记录，不假装执行）

    # ---- 动态编排（supervisor）----
    completed_steps: list[dict]  # 已执行步骤及结果摘要（supervisor 的输入）
    last_step_ok: bool  # 上一步是否产出了有效结果
    replan_count: int  # 已重规划次数（上限防死循环）
    supervisor_action: str  # 上一次决策：continue / replan / finish
    supervisor_reason: str
    needs_critic: bool  # image 刚执行完，等待 critic
    did_image: bool  # 本次任务是否执行过 image（finalize/路由用）

    # ---- 各 agent 结果 ----
    plan: list[str]  # 兼容旧字段：等价于 plan_steps
    planner_result: str
    research_result: str
    vision_result: str
    image_result: str
    #: planner 判定"无需任何步骤"时由 direct 节点作答。
    #: **必须在这里声明**：LangGraph 会按 state schema 过滤节点返回的键，
    #: 未声明的键会被静默丢弃（实测踩到：final_result 一直为空）。
    direct_result: str
    critic_result: str  # critic 的**原始**输出（保留以便排查解析失败）

    # ---- critic 结构化结论 ----
    critic_passed: bool
    critic_score: float
    critic_suggestions: str
    retry_count: int  # refine 次数

    # ---- 产物 ----
    image_bytes: bytes | None  # 生成的图片（供 critic 观察 / 最终返回）

    # ---- 收尾 ----
    final_result: str

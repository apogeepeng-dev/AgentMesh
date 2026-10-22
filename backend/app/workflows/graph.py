"""LangGraph orchestrator 图 + 路由（对应 PROJECT_PLAN §6.3 / §19.6）。

图结构（计划驱动，可跳过节点）：

    START → planner → [research] → [vision] → [image] → [critic → refine] → finalize → END

**这一步修掉的两个真 bug**（都是"看起来能跑、其实在烧钱"）：

1. **critic 契约不一致**：旧实现路由判 ``state["critic_result"] == "pass"``，
   而 critic agent 的提示词要求输出 JSON ``{"passed": ...}``。于是 ``== "pass"``
   **永远为假** → 每次任务都 refine 到上限 → 每轮真生一次图。
   现改为用 ``parse_critic_result`` 解析，布尔路由；解析失败按**未通过**处理
   （保守拒绝，靠上限兜底），与 ``agents/critic.py`` 的既有约定一致。
2. **refine 是无效重试**：critic 给出的 ``suggestions`` 从没传给下一轮 image。
   不传的话"refine"只是同一个 prompt 重抽一次卡，不是改进。
   现在 ``critic_suggestions`` 进 state，由 ``AgentSpec.render_instructions`` 拼进提示。

**路由为什么用"计划"而不是每次调 LLM**：planner 已经是一次 LLM 调用了，
让它顺便产出步骤列表，比"每个路由点再调一次 LLM"省很多；比关键词硬编码又能表达多步。
但模型输出 JSON 的遵循率并不稳定（项目历史上踩过两次），所以**必须有兜底**：
解析失败就退回关键词规则，并在 state 里标 ``plan_degraded``——不假装规划成功。
"""

from __future__ import annotations

import json
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.agents.critic import parse_critic_result
from app.workflows.agents import PLANNABLE_STEPS, Plan
from app.workflows.runtime import AgentRuntime, WorkflowAborted, wrap_agent
from app.workflows.state import WorkflowState

#: critic 判失败后最多 refine 的轮数（防止死循环，§22 难点之一）。
#: 注意这是"额外重做次数"，所以 image 节点最多被执行 MAX_REFINE_ROUNDS 次。
MAX_REFINE_ROUNDS = 2

#: 关键词兜底：planner 输出不可解析时用它决定步骤（保留旧行为，单步）
_KEYWORD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("image", ("图", "image", "画", "poster", "logo", "海报")),
    ("vision", ("看", "识别", "ocr", "vision", "图片内容")),
    ("research", ("搜", "查", "资料", "research", "知识库", "政策", "规定")),
)


def keyword_step(goal: str) -> str:
    """关键词路由（兜底用）。返回步骤名或空串。"""
    text = (goal or "").lower()
    for step, keywords in _KEYWORD_RULES:
        if any(keyword.lower() in text for keyword in keywords):
            return step
    return ""


def parse_plan(
    planner_output: str,
    *,
    goal: str,
    available_steps: set[str],
) -> Plan:
    """把 planner 的输出解析成可执行计划。

    三个关键决策：
    - **按能力裁剪**：计划里出现运行时跑不了的步骤（如知识库为空时的 research），
      直接移除并记入 ``dropped``，而不是留一个"注定失败"的步骤；
    - **去重 + 保序**：避免 image,image 这种重复烧钱的计划；
    - **解析失败退回关键词**：并标 ``degraded=True``，让上层/前端看得见。
    """
    requested: list[str] = []
    reason = ""
    degraded = False

    try:
        data = json.loads(planner_output.strip())
        if not isinstance(data, dict):
            raise ValueError("plan 不是对象")
        raw_steps = data.get("steps")
        if not isinstance(raw_steps, list):
            raise ValueError("steps 不是列表")
        requested = [str(step) for step in raw_steps]
        reason = str(data.get("reason") or "")
        if not requested and not reason:
            # 空计划且没给理由：多半是模型没按格式输出
            raise ValueError("空计划")
    except (json.JSONDecodeError, ValueError, TypeError):
        degraded = True
        fallback = keyword_step(goal)
        requested = [fallback] if fallback else []
        reason = f"planner 输出无法解析，已退回关键词规则（{fallback or '无匹配'}）"

    kept: list[str] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for step in requested:
        if step not in PLANNABLE_STEPS:
            dropped.append(step)
            continue
        if step not in available_steps:
            dropped.append(f"{step}（能力不可用）")
            continue
        if step in seen:
            continue
        seen.add(step)
        kept.append(step)

    return Plan(steps=kept, reason=reason, degraded=degraded, dropped=dropped)


# ---------------- 路由 ----------------


def _next_target(state: WorkflowState) -> str:
    """按计划队列决定下一个节点。"""
    steps = state.get("plan_steps") or []
    index = state.get("step_index", 0)
    if index < len(steps):
        return steps[index]
    # 计划走完：如果跑过 image，就要评审
    return "critic" if "image" in steps else "finalize"


def route_after_planner(state: WorkflowState) -> str:
    steps = state.get("plan_steps") or []
    if not steps:
        return "direct"
    return _next_target(state)


def route_after_step(state: WorkflowState) -> str:
    return _next_target(state)


def route_after_critic(state: WorkflowState) -> str:
    """通过 → finalize；未通过且未超限 → 回 image refine。"""
    if state.get("critic_passed"):
        return "finalize"
    if (
        state.get("image_bytes") is not None
        and state.get("retry_count", 0) < MAX_REFINE_ROUNDS
    ):
        return "image"
    return "finalize"


# ---------------- 节点 ----------------


def _make_planner_node(runtime: AgentRuntime, available_steps: set[str]) -> Any:
    """planner 节点：跑规划 agent，把输出解析成 ``plan_steps``。"""

    async def node(state: WorkflowState) -> dict[str, Any]:
        runtime.raise_if_aborted()
        agent = runtime.create_agent("planner")
        raw = await agent.run(state.get("goal", ""))
        if agent.controller.is_aborted or runtime.should_abort():
            raise WorkflowAborted("planner 执行期间被中止")

        plan = parse_plan(raw, goal=state.get("goal", ""), available_steps=available_steps)
        return {
            "planner_result": raw,
            "plan_steps": plan.steps,
            "plan": plan.steps,  # 兼容旧字段
            "plan_reason": plan.reason,
            "plan_degraded": plan.degraded,
            "dropped_steps": plan.dropped,
            "step_index": 0,
        }

    return node


def _make_step_node(runtime: AgentRuntime, agent_type: str) -> Any:
    """步骤节点：跑一个计划步骤，并把 step_index 前进一格。"""
    inner = wrap_agent(runtime, agent_type)

    async def node(state: WorkflowState) -> dict[str, Any]:
        updates = await inner(state)
        updates["step_index"] = state.get("step_index", 0) + 1
        return updates

    return node


def _make_critic_node(runtime: AgentRuntime) -> Any:
    """评审节点：解析 JSON 结论（契约与 ``agents/critic.py`` 对齐）。"""

    async def node(state: WorkflowState) -> dict[str, Any]:
        runtime.raise_if_aborted()
        agent = runtime.create_agent("critic", image_bytes=state.get("image_bytes"))
        raw = await agent.run(state.get("goal", ""))
        if agent.controller.is_aborted or runtime.should_abort():
            raise WorkflowAborted("critic 执行期间被中止")

        verdict = parse_critic_result(raw)
        retry = state.get("retry_count", 0) + (0 if verdict.passed else 1)
        return {
            "critic_result": raw,
            "critic_passed": verdict.passed,
            "critic_score": verdict.score,
            # 下一轮 image 的提示会带上它——这是 refine 真正生效的地方
            "critic_suggestions": verdict.suggestions,
            "retry_count": retry,
        }

    return node


def _make_finalize_node() -> Any:
    """收尾：按"有产物的优先"汇总最终结果。"""

    async def node(state: WorkflowState) -> dict[str, Any]:
        for key in ("image_result", "research_result", "vision_result", "direct_result"):
            value = state.get(key)
            if value:
                return {"final_result": value}
        return {"final_result": ""}

    return node


def build_orchestrator(
    runtime: AgentRuntime, *, available_steps: set[str] | None = None
) -> Any:
    """构建并编译编排图（带内存 checkpointer）。

    ``available_steps``：本次任务**真的能跑**的可选步骤。默认按运行时能力推断；
    ``vision`` 需要图片输入，默认不含（没有图却规划"看图"只会得到空结论）。
    """
    if available_steps is None:
        available_steps = {step for step in PLANNABLE_STEPS if runtime.can_run(step)} - {
            "vision"
        }

    graph = StateGraph(WorkflowState)
    graph.add_node("planner", _make_planner_node(runtime, available_steps))
    for step in PLANNABLE_STEPS:
        graph.add_node(step, _make_step_node(runtime, step))
    graph.add_node("critic", _make_critic_node(runtime))
    graph.add_node("direct", wrap_agent(runtime, "direct"))
    graph.add_node("finalize", _make_finalize_node())

    graph.add_edge(START, "planner")
    graph.add_conditional_edges(
        "planner",
        route_after_planner,
        {"research": "research", "vision": "vision", "image": "image",
         "direct": "direct", "finalize": "finalize"},
    )
    for step in PLANNABLE_STEPS:
        graph.add_conditional_edges(
            step,
            route_after_step,
            {"research": "research", "vision": "vision", "image": "image",
             "critic": "critic", "finalize": "finalize"},
        )
    graph.add_edge("direct", "finalize")
    graph.add_conditional_edges(
        "critic", route_after_critic, {"image": "image", "finalize": "finalize"}
    )
    graph.add_edge("finalize", END)

    return graph.compile(checkpointer=MemorySaver())

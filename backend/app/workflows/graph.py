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

import asyncio
import json
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.agents.critic import parse_critic_result
from app.agents.image_critic import evaluate_image
from app.runtime.event.events import EventType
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


def _critic_updates(
    state: WorkflowState,
    *,
    passed: bool,
    score: float,
    suggestions: str,
    raw: str,
) -> dict[str, Any]:
    """把评审结论写成 state 更新（两种评审器共用，保证状态形状一致）。"""
    retry = state.get("retry_count", 0) + (0 if passed else 1)
    return {
        "critic_result": raw,
        "critic_passed": passed,
        "critic_score": score,
        # 下一轮 image 的提示会带上它——这是 refine 真正生效的地方
        "critic_suggestions": suggestions,
        "retry_count": retry,
    }


def _emit_critic_verdict(
    runtime: AgentRuntime,
    *,
    passed: bool,
    score: float,
    suggestions: str,
    evaluator: str,
) -> None:
    """把评审结论写进事件流。

    为什么必须发事件：评审结论**驱动 refine**（每次重做都真花钱），
    如果只留在 graph state 里，事后既查不到"为什么又生了一次图"，
    也无法统计评审通过率。事件流是这个项目的唯一事实源，这类决策必须留痕。
    """
    runtime.event_stream.create_event(
        EventType.SYSTEM,
        {
            "event": "critic_verdict",
            "evaluator": evaluator,
            "passed": passed,
            "score": score,
            "suggestions": suggestions,
            "model": runtime.model_id,
        },
    )


def _make_critic_node(runtime: AgentRuntime) -> Any:
    """评审节点：按模型能力选评审器。

    **为什么需要两条路**：VLM 评审要"看"图（`ImageOperator` 会产出 image_url 内容块），
    而纯文本模型（如默认的 deepseek-chat）收到 image_url 会被上游 **400**
    —— 项目真实踩过。若强行让 critic 走模型，图像任务在默认配置下会直接失败。

    所以：模型能看图 → VLM 评审（可判构图/语义）；看不了图 → 用已实现的
    **像素级启发式评审器**（`agents/image_critic.evaluate_image`，解码后判尺寸/亮度/
    色彩/对比度）。后者零 LLM 调用、确定性、可测，代价是判不了"画得对不对"，
    只能判"是不是一张坏图"。这个取舍会写进事件，让用户知道评审强度。
    """

    async def node(state: WorkflowState) -> dict[str, Any]:
        runtime.raise_if_aborted()
        image = state.get("image_bytes")

        if image is None:
            # 没有图就没有"评审"这回事：**不要**去调模型评一个不存在的对象
            # （那既是白花一次调用，也会让模型凭空编出结论）。
            _emit_critic_verdict(
                runtime,
                passed=False,
                score=0.0,
                suggestions="未生成图片，无法评审",
                evaluator="skipped",
            )
            return _critic_updates(
                state,
                passed=False,
                score=0.0,
                suggestions="未生成图片，无法评审",
                raw=json.dumps({"passed": False, "evaluator": "skipped"}, ensure_ascii=False),
            )

        if not runtime.supports_vision:
            # 像素级评审：放线程池，避免解码大图阻塞事件循环
            verdict = await asyncio.to_thread(evaluate_image, image)
            raw = json.dumps(
                {
                    # 只有**客观缺陷**才判"未通过"→ 触发重做。
                    # 风格问题（色彩单一/对比度一般）只写进 suggestions，不重做：
                    # 重做一次真花钱真等时间，而"黑白极简风"是合法作品。
                    "passed": not verdict.hard_fail,
                    "score": verdict.score,
                    "suggestions": verdict.suggestions,
                    "defects": verdict.defects,
                    "evaluator": "pixel-heuristic",
                    "model": runtime.model_id,
                },
                ensure_ascii=False,
            )
            _emit_critic_verdict(
                runtime,
                passed=not verdict.hard_fail,
                score=verdict.score,
                suggestions=verdict.suggestions,
                evaluator="pixel-heuristic",
            )
            return _critic_updates(
                state,
                passed=not verdict.hard_fail,
                score=verdict.score,
                suggestions=verdict.suggestions,
                raw=raw,
            )

        agent = runtime.create_agent("critic", image_bytes=image)
        raw = await agent.run(state.get("goal", ""))
        if agent.controller.is_aborted or runtime.should_abort():
            raise WorkflowAborted("critic 执行期间被中止")

        verdict_result = parse_critic_result(raw)
        _emit_critic_verdict(
            runtime,
            passed=verdict_result.passed,
            score=verdict_result.score,
            suggestions=verdict_result.suggestions,
            evaluator="vlm",
        )
        return _critic_updates(
            state,
            passed=verdict_result.passed,
            score=verdict_result.score,
            suggestions=verdict_result.suggestions,
            raw=raw,
        )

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
    runtime: AgentRuntime,
    *,
    available_steps: set[str] | None = None,
    preset_plan: list[str] | None = None,
) -> Any:
    """构建并编译编排图（带内存 checkpointer）。

    ``available_steps``：本次任务**真的能跑**的可选步骤。默认按运行时能力推断；
    ``vision`` 需要图片输入，默认不含（没有图却规划"看图"只会得到空结论）。

    ``preset_plan``：**已知计划时跳过 planner**。目的是省掉一次无意义的 LLM 调用——
    纯图像任务的意图关键词已经能唯一确定计划，再问一次 planner 只是多花一次往返和
    几百 token。歧义目标（多意图）才走 planner。调用方需把同样的计划作为
    初始 state 的 ``plan_steps`` 传入。
    """
    if available_steps is None:
        available_steps = {step for step in PLANNABLE_STEPS if runtime.can_run(step)} - {
            "vision"
        }

    graph = StateGraph(WorkflowState)
    for step in PLANNABLE_STEPS:
        graph.add_node(step, _make_step_node(runtime, step))
    graph.add_node("critic", _make_critic_node(runtime))
    graph.add_node("direct", wrap_agent(runtime, "direct"))
    graph.add_node("finalize", _make_finalize_node())

    step_targets: dict[str, str] = {
        "research": "research",
        "vision": "vision",
        "image": "image",
        "critic": "critic",
        "finalize": "finalize",
    }

    if preset_plan is None:
        graph.add_node("planner", _make_planner_node(runtime, available_steps))
        graph.add_edge(START, "planner")
        graph.add_conditional_edges(
            "planner",
            route_after_planner,
            {**step_targets, "direct": "direct"},
        )
    else:
        # 计划已给定：直接从第一步开始（初始 state 里必须带 plan_steps）
        graph.add_conditional_edges(
            START, route_after_planner, {**step_targets, "direct": "direct"}
        )

    for step in PLANNABLE_STEPS:
        graph.add_conditional_edges(step, route_after_step, step_targets)
    graph.add_edge("direct", "finalize")
    graph.add_conditional_edges(
        "critic", route_after_critic, {"image": "image", "finalize": "finalize"}
    )
    graph.add_edge("finalize", END)

    return graph.compile(checkpointer=MemorySaver())

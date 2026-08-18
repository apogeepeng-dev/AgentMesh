"""LangGraph orchestrator 图 + 路由（对应 PROJECT_PLAN §6.3 / §19.6）。

图结构：planner → supervisor 路由 → research/vision/image → critic →（refine 回边 | finalize）。
critic 只对 image 结果做 refine 回边（§6.3 的图像生成自检闭环）；refine 有上限，防死循环。
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.workflows.runtime import AgentRuntime, wrap_agent
from app.workflows.state import WorkflowState

# critic 判失败后最多 refine 的轮数（防止死循环，§22 难点之一）
MAX_REFINE_ROUNDS = 2

# planner 之后 supervisor 可路由到的 agent
_ROUTABLE_AGENTS = ("research", "vision", "image")


def supervisor_route(state: WorkflowState) -> str:
    """Supervisor 路由：按目标/计划关键词决定下一个 agent（MVP 规则版，Phase 6+ 换 LLM 路由）。"""
    text = (
        f"{state.get('goal', '')} "
        f"{' '.join(state.get('plan', []))} "
        f"{state.get('planner_result', '')}"
    )
    lowered = text.lower()
    if "图" in text or "image" in lowered:
        return "image"
    if "看" in text or "vision" in lowered or "ocr" in lowered:
        return "vision"
    if "搜" in text or "research" in lowered or "查" in text:
        return "research"
    return "finalize"


def critic_route(state: WorkflowState) -> str:
    """Critic 路由：通过/超限 → finalize；image 未通过且未超限 → 回边 refine。"""
    if state.get("critic_result") == "pass":
        return "finalize"
    if state.get("image_result") is not None and state.get("retry_count", 0) < MAX_REFINE_ROUNDS:
        return "image"
    return "finalize"


def _make_critic_node(runtime: AgentRuntime) -> Any:
    """critic 节点：跑 critic agent，判失败则累加 retry_count。"""

    async def node(state: WorkflowState) -> dict[str, Any]:
        agent = runtime.create_agent("critic")
        unsubscribe = agent.event_stream.subscribe(runtime.global_bus.send_event)
        try:
            result = await agent.run(state.get("goal", ""))
        finally:
            unsubscribe()
        passed = result.strip().lower() == "pass"
        retry = state.get("retry_count", 0) + (0 if passed else 1)
        return {"critic_result": result, "retry_count": retry}

    return node


def _make_finalize_node() -> Any:
    """finalize 节点：汇总各 agent 结果，产出 final_result。"""

    async def node(state: WorkflowState) -> dict[str, Any]:
        final = (
            state.get("image_result")
            or state.get("research_result")
            or state.get("vision_result")
            or state.get("planner_result")
            or ""
        )
        return {"final_result": final}

    return node


def build_orchestrator(runtime: AgentRuntime) -> Any:
    """构建编排图并编译（带内存 checkpointer）。

    返回值类型为 langgraph 的 CompiledStateGraph，用 Any 避免泛型噪声。
    """
    g = StateGraph(WorkflowState)

    g.add_node("planner", wrap_agent(runtime, "planner"))
    for name in _ROUTABLE_AGENTS:
        g.add_node(name, wrap_agent(runtime, name))
    g.add_node("critic", _make_critic_node(runtime))
    g.add_node("finalize", _make_finalize_node())

    g.add_edge(START, "planner")
    g.add_conditional_edges(
        "planner",
        supervisor_route,
        {"research": "research", "vision": "vision", "image": "image", "finalize": "finalize"},
    )
    for name in _ROUTABLE_AGENTS:
        g.add_edge(name, "critic")
    g.add_conditional_edges("critic", critic_route, {"image": "image", "finalize": "finalize"})
    g.add_edge("finalize", END)

    return g.compile(checkpointer=MemorySaver())

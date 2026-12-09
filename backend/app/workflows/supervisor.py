"""动态编排的 supervisor：在计划执行过程中决定“下一步做什么”。

对标主流 Agent：
- **Claude Code**：主 Agent 每轮根据工具结果决定下一步，todo 列表可增删；
- **Qoder Quest**：计划不是一次性写死，执行中可以更新；
- **DeepSeek harness**：编排决策要结构化、可回放、可归因。

这里不推翻 planner，而是在它之上加一层“执行中复核”：
- ``adaptive``：只在计划走完、步骤结果为空/失败、或显式要求时调 LLM；
- ``always``：每一步后都调 LLM。两者都有硬上限防死循环。

supervisor 的输出是结构化 JSON，解析失败会退回“按原计划继续/结束”，
不假装决策成功（与 planner 的 ``degraded`` 处理一致）。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from app.workflows.agents import PLANNABLE_STEPS

_ACTIONS = frozenset({"continue", "replan", "finish"})
_OBJECT_START = re.compile(r"\{")


@dataclass
class SupervisorDecision:
    """一次 supervisor 决策。"""

    action: str = "continue"
    steps: list[str] = field(default_factory=list)
    reason: str = ""
    degraded: bool = False


def _extract_object(raw: str) -> dict | None:
    try:
        data = json.loads(raw.strip())
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, TypeError):
        pass

    decoder = json.JSONDecoder()
    for match in _OBJECT_START.finditer(raw):
        try:
            data, _ = decoder.raw_decode(raw[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and "action" in data:
            return data
    return None


def parse_supervisor_decision(
    raw: str,
    *,
    available_steps: set[str],
    fallback_steps: list[str],
) -> SupervisorDecision:
    """解析 supervisor 输出，并做能力裁剪/去重/兜底。

    ``fallback_steps`` 是当前计划里还没执行的步骤；解析失败时沿用它，
    而不是让图停在一个没有下一步的状态。
    """
    data = _extract_object(raw or "")
    if data is None:
        return SupervisorDecision(
            action="continue" if fallback_steps else "finish",
            steps=list(fallback_steps),
            reason="supervisor 输出无法解析，退回原计划",
            degraded=True,
        )

    action = str(data.get("action") or "continue").strip().lower()
    degraded = False
    if action not in _ACTIONS:
        action = "continue" if fallback_steps else "finish"
        degraded = True

    raw_steps = data.get("steps")
    steps: list[str] = []
    if isinstance(raw_steps, list):
        for step in raw_steps:
            name = str(step)
            if name not in PLANNABLE_STEPS or name not in available_steps:
                continue
            if name in steps:
                continue
            steps.append(name)
            if len(steps) >= 3:
                break

    if action == "replan" and not steps:
        action = "continue" if fallback_steps else "finish"
        steps = list(fallback_steps)
        degraded = True

    return SupervisorDecision(
        action=action,
        steps=steps,
        reason=str(data.get("reason") or ""),
        degraded=degraded,
    )


SUPERVISOR_SYSTEM = """You are the supervisor of a multi-agent workflow.
You see the goal, the steps already completed, their results, and the remaining
plan. Decide what to do next. Output ONLY a JSON object:

{"action": "continue" | "replan" | "finish",
 "steps": ["research"|"vision"|"image", ...],
 "reason": "one sentence"}

Rules:
- "continue": the remaining plan is still valid; use it (you may omit steps).
- "replan": replace the remaining plan because results changed the approach.
  Provide 1-3 steps, only from the available steps.
- "finish": the goal is satisfied, or no further useful step exists.
- Do not repeat a step whose result is already sufficient.
- For image tasks, the critic runs automatically; do not plan a "critic" step.
"""


def build_supervisor_prompt(
    *,
    goal: str,
    completed: list[dict],
    remaining: list[str],
    available_steps: set[str],
    last_result: str = "",
    last_ok: bool = True,
    replan_count: int = 0,
    critic_passed: bool | None = None,
    critic_score: float | None = None,
    critic_suggestions: str = "",
) -> str:
    """把工作流状态渲染成 supervisor 的 user prompt。"""
    completed_lines = []
    for item in completed[-6:]:
        step = item.get("step", "?")
        result = str(item.get("result") or "").strip()
        if len(result) > 800:
            result = result[:800] + "…"
        completed_lines.append(f"- {step}: {result or '（空结果）'}")
    if not completed_lines:
        completed_lines.append("- （还没有执行任何步骤）")

    critic_line = ""
    if critic_passed is not None:
        critic_line = (
            f"Critic verdict: passed={critic_passed}, score={critic_score}\n"
            f"Critic suggestions: {(critic_suggestions or '（无）')[:600]}\n"
        )

    return (
        f"Goal:\n{goal}\n\n"
        f"Completed steps:\n" + "\n".join(completed_lines) + "\n\n"
        f"Remaining plan: {remaining or '[]'}\n"
        f"Available steps: {sorted(available_steps)}\n"
        f"Last step ok: {last_ok}\n"
        f"Replans used: {replan_count}\n"
        f"{critic_line}\n"
        f"Last step result:\n{(last_result or '（空）')[:1200]}"
    )

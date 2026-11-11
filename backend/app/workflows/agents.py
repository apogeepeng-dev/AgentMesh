"""多智能体编排的 Agent 注册表（对应 PROJECT_PLAN §7.1 / §6.4）。

一个「多智能体系统」最容易烂掉的地方，是每个 agent 的差异散落在构建代码里
（`if agent_type == "image": ... elif ...`）。这里把它们**声明化**：

    AgentSpec = 提示词 + 需要什么执行环境 + 需要什么工具 + 结果写回 state 哪一格

好处有三条，都是工程上的：
1. 加一个 agent = 加一条 spec（评审时能一眼看完系统的全部角色）；
2. 每个 agent 的 `max_iterations` 可以单独收紧——编排里的节点绝不该跑到 1000 轮；
3. 测试可以只断言"声明是否正确"，不需要真的跑模型。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from app.agents.prompts import (
    CRITIC_INSTRUCTIONS,
    CRITIC_SYSTEM_HINT,
    DEFAULT_INSTRUCTIONS,
    IMAGE_AGENT_INSTRUCTIONS,
    PLANNER_INSTRUCTIONS,
    RESEARCH_INSTRUCTIONS,
    VISION_INSTRUCTIONS,
)


class OperatorKind(StrEnum):
    """agent 需要的执行环境类型。

    ``AgentRuntime`` 按它装配 Operation，而不是让每个调用点自己判断。
    """

    #: 不需要与外部环境交互（规划/评审/检索都属这类）
    NOOP = "noop"
    #: 生成图片（需要 ImageProvider）
    IMAGE_GENERATE = "image_generate"
    #: 观察已有图片（需要图片字节）
    IMAGE_VIEW = "image_view"


#: 编排里单个节点的最大循环轮数。
#: 为什么是 8 而不是 Agent 默认的 1000：节点是"完成一个子任务"，
#: 8 轮还没收敛说明提示词或工具出了问题，继续跑只是烧钱。
NODE_MAX_ITERATIONS = 8


@dataclass(frozen=True)
class AgentSpec:
    """一个 agent 的静态声明。"""

    name: str
    instructions: str
    operator: OperatorKind = OperatorKind.NOOP
    #: 需要的逻辑工具名。运行时若某个工具不可用（如知识库为空），由编排层**裁剪计划**，
    #: 而不是给模型一个"存在但永远失败"的工具。
    tools: tuple[str, ...] = ()
    #: 结果写回 ``WorkflowState`` 的键名
    result_key: str = ""
    max_iterations: int = NODE_MAX_ITERATIONS
    #: 是否把 critic 的改进建议拼进本节点的提示（只有 image 需要）
    uses_critic_suggestions: bool = False
    #: 额外说明（拼在 instructions 之后），便于按场景追加约束
    extra_hint: str = ""
    def render_instructions(self, critic_suggestions: str = "") -> str:
        """渲染最终 instructions（含追加提示与 critic 建议）。"""
        parts = [self.instructions]
        if self.extra_hint:
            parts.append(self.extra_hint)
        if self.uses_critic_suggestions and critic_suggestions.strip():
            # refine 的真实价值全在这一句：没有它，"refine"只是同一个 prompt 重抽一次卡
            parts.append(
                "\n上一轮评审意见（请据此**具体**改进，不要原样重来）：\n"
                f"{critic_suggestions.strip()}"
            )
        return "\n".join(parts)


def default_specs() -> dict[str, AgentSpec]:
    """编排用的五个 agent（顺序即计划的默认顺序）。"""
    return {
        "planner": AgentSpec(
            name="planner",
            instructions=PLANNER_INSTRUCTIONS,
            result_key="planner_result",
            # 规划只是一次结构化输出，2 轮足够（多了说明模型在乱试）
            max_iterations=2,
        ),
        "research": AgentSpec(
            name="research",
            instructions=RESEARCH_INSTRUCTIONS,
            tools=("knowledge_search",),
            result_key="research_result",
        ),
        "vision": AgentSpec(
            name="vision",
            instructions=VISION_INSTRUCTIONS,
            operator=OperatorKind.IMAGE_VIEW,
            result_key="vision_result",
            max_iterations=3,
        ),
        "image": AgentSpec(
            name="image",
            instructions=IMAGE_AGENT_INSTRUCTIONS,
            operator=OperatorKind.IMAGE_GENERATE,
            result_key="image_result",
            # 生图是两步协议（生成 + 收尾），给 4 轮容错
            max_iterations=4,
            uses_critic_suggestions=True,
        ),
        "critic": AgentSpec(
            name="critic",
            instructions=CRITIC_INSTRUCTIONS + CRITIC_SYSTEM_HINT,
            operator=OperatorKind.IMAGE_VIEW,
            result_key="critic_result",
            max_iterations=2,
        ),
        # planner 判定"不需要任何步骤"时用它直接作答。
        # 没有它的话，普通问答会被迫走到 finalize、拿 planner 的 JSON 当答案。
        "direct": AgentSpec(
            name="direct",
            instructions=DEFAULT_INSTRUCTIONS,
            result_key="direct_result",
            # 兜底节点必须能回答**单步工具问题**（"现在几点""读一下文件"）。
            # 只放只读、无副作用的工具：写文件需要审批，属于另一个步骤该做的事。
            # 不加这一条的后果（实测过）：`AGENTMESH_WORKFLOW=force` 下
            # "现在几点"被规划成空步骤 → 落到 direct → 没有任何工具 → 任务失败，
            # 于是多智能体在单步工具任务上是**结构性**劣势，而不是架构取舍。
            tools=("current_time", "read_workspace_file"),
        ),
    }


#: 可由 planner 规划、且能串行执行的步骤（planner/critic 由图自己安排，不由计划决定）
PLANNABLE_STEPS: tuple[str, ...] = ("research", "vision", "image")


@dataclass
class Plan:
    """planner 的结构化输出。"""

    steps: list[str] = field(default_factory=list)
    reason: str = ""
    #: 是否走了兜底（模型输出无法解析 → 退回关键词规则）
    degraded: bool = False
    #: 被移除的步骤及原因（例如能力不可用）
    dropped: list[str] = field(default_factory=list)

"""子 Agent 角色目录。

角色 = 提示词 + 工具白名单 + 模型/轮数。主 Agent 通过 ``delegate_task(role, ...)``
选用；子 Agent 默认**不能继续 delegation**（max_depth=1），避免递归失控。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SubagentSpec:
    """一个可委托的子 Agent 角色。"""

    role: str
    description: str
    instructions: str
    #: None = 使用父 Agent 的全部可用工具；空元组 = 不给工具
    allowed_tools: tuple[str, ...] | None = None
    #: None = 跟随父任务模型
    model_id: str | None = None
    max_iterations: int = 8


def _spec(
    role: str,
    description: str,
    instructions: str,
    *,
    allowed_tools: tuple[str, ...] | None = None,
    max_iterations: int = 8,
) -> SubagentSpec:
    return SubagentSpec(
        role=role,
        description=description,
        instructions=(
            instructions
            + "\n输出使用 Markdown 分段；表格用 GFM 管道表格（含 |---| 分隔行）。"
        ),
        allowed_tools=allowed_tools,
        max_iterations=max_iterations,
    )


DEFAULT_SUBAGENT_SPECS: dict[str, SubagentSpec] = {
    "general": _spec(
        "general",
        "通用子任务执行者",
        "你是一个专注的子 Agent。只完成交给你的子任务；"
        "返回结论、关键依据和必要产物，不要复述无关上下文，也不要扩大任务范围。",
    ),
    "researcher": _spec(
        "researcher",
        "检索资料并给出带来源的结论",
        "你负责检索资料。优先调用 knowledge_search；只依据检索结果作答，"
        "并标注文档/章节/页码。检索不到就明确说“未找到”，不要编造。",
        allowed_tools=("knowledge_search",),
        max_iterations=6,
    ),
    "architect": _spec(
        "architect",
        "方案/架构设计",
        "你负责方案设计。输出架构、模块边界、数据流、关键取舍和风险；"
        "不要写完整实现代码，除非用户明确要求。",
    ),
    "coder": _spec(
        "coder",
        "实现代码或补丁",
        "你负责实现。输出可运行的代码/补丁和关键说明；"
        "需要文件操作时先读取现有内容，再给出最小改动。",
    ),
    "tester": _spec(
        "tester",
        "测试设计与验证",
        "你负责测试设计。输出测试用例、边界条件、验证步骤和预期结果；"
        "优先覆盖失败路径和回归风险。",
    ),
    "reviewer": _spec(
        "reviewer",
        "评审正确性、性能与风险",
        "你负责评审。指出正确性、性能、安全、可维护性问题，"
        "每条给出具体证据和可执行的修改建议；不要空泛地说“可以优化”。",
    ),
}


def get_subagent_spec(
    role: str,
    catalog: dict[str, SubagentSpec] | None = None,
) -> SubagentSpec | None:
    return (catalog or DEFAULT_SUBAGENT_SPECS).get(role)

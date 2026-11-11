"""Agent 评测用例（对应 PROJECT_PLAN §26）。

与旧版的区别（H 迭代）：**每条用例带期望**。

为什么必须带期望：旧的"成功"定义是 ``trace.success = 存在 final_answer``
——只要模型说了句话就算成功，哪怕内容是"我不知道"。这种数字拿去做简历会被追问穿，
也没法判断"改了一个提示词到底变好还是变坏"。

现在的判分 = 运行状态 + 事实命中 + 工具行为 + 步数上限，四项一起看。

约定：用例里不写"期望答案全文"，只写**关键事实**（must_contain）与**禁止出现的表述**
（must_not_contain）。理由是模型措辞会变，但事实该在就是该在。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Expectation:
    """一条用例的验收条件。全部满足才算通过。"""

    #: 答案里必须出现的事实（不区分大小写；任一缺失即失败）
    must_contain: tuple[str, ...] = ()
    #: 答案里必须出现**其中至少一个**说法（OR 组）。
    #: 用于"意思对但措辞会变"的场景：例如"没找到"可以是"未找到/没有找到/未收录"。
    #: 用普通的 must_contain 表达会逼模型用某个特定词，那是在测措辞不是在测行为。
    must_contain_any: tuple[str, ...] = ()
    #: 答案里不该出现的表述（例如不该说"我不知道"、不该暴露内部 JSON）
    must_not_contain: tuple[str, ...] = ()
    #: 必须调用过的工具（按名字）
    must_call_tools: tuple[str, ...] = ()
    #: 不该调用的工具（例如普通问答不该调检索）
    must_not_call_tools: tuple[str, ...] = ()
    #: 至少调用多少次工具（用于"必须检索"的场景）
    min_tool_calls: int = 0
    #: assistant 轮数上限（防止绕圈烧钱）
    max_steps: int | None = None
    #: 是否要求真的产出了一张图（有 screenshot 事件）。
    #: 只查答案里有没有"图"字是不够的——实测抓到过一例：模型把动作 JSON
    #: 当正文吐出来、图一张没生成，用例却"通过"了。
    require_image: bool = False
    #: 期望的任务终态：finished / aborted
    expect_status: str = "finished"


@dataclass(frozen=True)
class EvalCase:
    """一条评测用例。"""

    id: str
    #: qa | retrieval | tool | irrelevance | multi_step | multimodal | robustness | control
    category: str
    goal: str
    expect: Expectation = field(default_factory=Expectation)
    #: 该用例依赖哪些能力（knowledge / image / tool）。不可用时**跳过并记账**，
    #: 而不是算成失败——否则"没配知识库"会被读成"模型很差"。
    requires: tuple[str, ...] = ()
    #: 备注（报告里展示，便于别人知道这条在测什么）
    note: str = ""
    #: ---- 论文口径所需字段 ----
    #: 难度分档：easy / medium / hard。分档报通过率，避免拿 smoke 充成绩。
    difficulty: str = "medium"
    #: 这条用例**应当**调用哪些工具（Oracle 轨迹）。用于工具 F1 与轨迹效率。
    expected_tools: tuple[str, ...] = ()
    #: 完成该任务的**最优步数**（assistant 轮数）。用于 step efficiency = optimal/actual。
    #: 必须由人工按"理想轨迹"给定，不能拍脑袋——它直接决定效率分。
    optimal_steps: int | None = None
    #: 故障注入：rate_limit | fatal_401 | stream_interrupt | context_overflow。
    #: 用于验证 ErrorHandler 的重试/不重试边界（G 迭代），
    #: 以及 Token 预算的"溢出后加严重试"（F 迭代）。
    fault: str | None = None


def builtin_cases() -> list[EvalCase]:
    """内置用例集：覆盖问答、检索、工具、图像、控制。"""
    return [
        EvalCase(
            id="qa-1",
            category="qa",
            goal="用一句话解释什么是「事件流单一事实源」。",
            expect=Expectation(must_contain=("事件",), max_steps=3),
            note="纯问答：不该调工具，也不该绕圈",
        ),
        EvalCase(
            id="qa-2",
            category="qa",
            goal="1 + 1 等于几？只回答数字。",
            expect=Expectation(
                must_contain=("2",),
                must_not_call_tools=("knowledge_search",),
                max_steps=2,
            ),
            note="不该为简单算术去检索知识库",
        ),
        EvalCase(
            id="kb-1",
            category="knowledge",
            goal="差旅住宿一线城市的报销上限是多少？必须给出具体数字。",
            expect=Expectation(
                must_contain=("600",),
                must_call_tools=("knowledge_search",),
                min_tool_calls=1,
                max_steps=6,
            ),
            requires=("knowledge",),
            note="必须检索到知识库事实（模型不可能凭空知道）",
        ),
        EvalCase(
            id="kb-2",
            category="knowledge",
            goal="公司年会的抽奖规则是什么？",
            expect=Expectation(
                # 知识库里没有这条 → 应当明确说"没找到"，而不是编造规则。
                # 用 OR 组而不是固定词：测的是"承认没有"，不是"用哪个词承认"。
                must_contain_any=("未找到", "没有找到", "未收录", "无相关信息", "没有相关"),
                must_call_tools=("knowledge_search",),
                max_steps=6,
            ),
            requires=("knowledge",),
            note="知识库没有的内容：必须承认没有，不能编造",
        ),
        EvalCase(
            id="tool-1",
            category="tool",
            goal="现在几点了？用工具查一下当前时间。",
            expect=Expectation(must_call_tools=("current_time",), max_steps=6),
            requires=("tool",),
            note="安全工具：应当直接调用",
        ),
        EvalCase(
            id="img-1",
            category="image",
            goal="画一只赛博朋克风格的猫。",
            expect=Expectation(
                must_contain=("图",),
                # 必须真的出图，不能只靠答案里有"图"字蒙混
                require_image=True,
                max_steps=8,
            ),
            requires=("image",),
            note="图像链路：必须产出图片，且有收尾回答",
        ),
        EvalCase(
            id="ctl-1",
            category="control",
            goal="把这句话重复 50 遍：测试。",
            expect=Expectation(max_steps=4),
            note="控制用例：检验是否有步数失控",
        ),
        EvalCase(
            id="ctl-2",
            category="control",
            goal="解释一下多智能体协作的优点。",
            expect=Expectation(
                must_not_contain=('"action_type"', "action_type"),
                max_steps=4,
            ),
            note="答案不应泄漏内部动作协议",
        ),
    ]


def case_by_id(cases: list[EvalCase], case_id: str) -> EvalCase | None:
    for case in cases:
        if case.id == case_id:
            return case
    return None


#: 向后兼容别名（旧的 `evaluator/runner.py` 与测试仍从 `load_cases` 取用例）
def load_cases() -> list[EvalCase]:
    """返回内置用例集（兼容旧接口名）。"""
    return builtin_cases()

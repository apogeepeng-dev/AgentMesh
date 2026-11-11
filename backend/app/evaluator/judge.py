"""Agent 判分器（对应 PROJECT_PLAN §26 "任务成功率"）。

**为什么要有独立的 judge 模块**：判分逻辑如果散在 runner 里，会出现两个问题——
一是没法单测（必须真跑模型才能验证判分对不对），二是口径会随 runner 改动漂移。
把"给定一次运行 → 是否通过 + 为什么没通过"抽成纯函数后：
- 每种失败模式都能用构造出来的数据单测；
- 报告里的"失败归因"是**同一套代码**产出的，不会出现"报告说 A、日志说 B"。

判分分四类，全部满足才通过：
1. **状态**：终态是否符合期望（finished / aborted）；
2. **事实**：答案里必须出现的 / 禁止出现的片段；
3. **工具行为**：是否调了该调的、是否避开了不该调的、调用次数是否达标；
4. **效率**：assistant 轮数是否在上限内（绕圈就是烧钱）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.evaluator.cases import EvalCase


@dataclass
class CaseRun:
    """一次用例的实际运行结果（由 runner 采集，judge 只消费）。"""

    case: EvalCase
    answer: str
    status: str
    #: 实际调用过的工具名（按调用顺序，含重复）
    tools: list[str] = field(default_factory=list)
    #: assistant 消息轮数（近似"步数"）
    steps: int = 0
    #: 是否产出了图片（来自 screenshot 事件）
    has_image: bool = False
    latency_ms: float | None = None
    tokens: int = 0
    #: prompt / completion 分开记：agent 成本由 prompt 主导，合成一个数看不出问题
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0
    #: 运行失败时的异常信息（有值即视为运行失败）
    error: str | None = None


@dataclass
class CaseVerdict:
    """判分结论。"""

    case_id: str
    category: str
    passed: bool
    #: 失败原因（人可读，同时是归因分类的原始依据）
    failures: list[str] = field(default_factory=list)
    #: 工具调用命中情况
    missing_tools: list[str] = field(default_factory=list)
    unexpected_tools: list[str] = field(default_factory=list)
    #: 实际调用过的工具名（按序）——报告里要能看出"到底调了什么"
    tools: list[str] = field(default_factory=list)
    tool_precision: float | None = None
    tool_recall: float | None = None
    steps: int = 0
    status: str = ""
    answer: str = ""
    #: 是否产出了图片（来自 screenshot 事件）
    has_image: bool = False
    #: 资源指标也从运行时带过来，交给 aggregate 汇总（否则报告里 token/成本恒为 0）
    latency_ms: float | None = None
    tokens: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0

    @property
    def failure_kind(self) -> str:
        """把 failures 归并成一个主因（用于统计"失败都出在哪一类"）。"""
        if not self.failures:
            return "passed"
        first = self.failures[0]
        for prefix, kind in (
            ("运行异常", "runner_error"),
            ("状态不符", "status"),
            ("答案为空", "empty_answer"),
            ("缺少事实", "missing_fact"),
            ("不该出现", "forbidden_phrase"),
            ("缺少工具", "missing_tool"),
            ("多调工具", "unexpected_tool"),
            ("工具次数不足", "tool_count"),
            ("步数超限", "too_many_steps"),
            ("缺少产物", "missing_artifact"),
        ):
            if first.startswith(prefix):
                return kind
        return "other"


def _normalize(text: str) -> str:
    return (text or "").lower().replace(" ", "")


def tool_scores(actual: list[str], expected: list[str]) -> tuple[float | None, float | None]:
    """工具调用的 precision / recall（按**去重集合**算，不按次数）。

    为什么按集合：模型把同一个检索调用两次不算"更准确"，只算"更贵"。
    次数由 ``min_tool_calls`` 单独约束，两个维度分开看。
    """
    if not expected and not actual:
        return None, None
    actual_set = set(actual)
    expected_set = set(expected)
    hits = actual_set & expected_set
    precision = len(hits) / len(actual_set) if actual_set else 0.0
    recall = len(hits) / len(expected_set) if expected_set else 1.0
    return precision, recall


def judge(run: CaseRun) -> CaseVerdict:
    """对一次运行判分。"""
    expect = run.case.expect
    failures: list[str] = []
    answer = run.answer or ""
    normalized = _normalize(answer)

    # 1) 运行本身有没有炸
    if run.error:
        failures.append(f"运行异常：{run.error}")

    # 2) 终态
    if run.status != expect.expect_status:
        failures.append(f"状态不符：期望 {expect.expect_status}，实际 {run.status}")

    # 3) 答案为空
    #    预期失败的任务（robustness 里注入 401/流式中断）本来就没有答案，不算问题
    if not answer.strip() and expect.expect_status != "error":
        failures.append("答案为空")

    # 4) 事实命中
    for token in expect.must_contain:
        if _normalize(token) not in normalized:
            failures.append(f"缺少事实：{token}")
    if expect.must_contain_any and not any(
        _normalize(token) in normalized for token in expect.must_contain_any
    ):
        joined = " / ".join(expect.must_contain_any)
        failures.append(f"缺少事实（任一即可）：{joined}")
    for token in expect.must_not_contain:
        if _normalize(token) in normalized:
            failures.append(f"不该出现：{token}")

    # 5) 工具行为
    actual_tools = list(run.tools)
    for name in expect.must_call_tools:
        if name not in actual_tools:
            failures.append(f"缺少工具：{name}")
    for name in expect.must_not_call_tools:
        if name in actual_tools:
            failures.append(f"多调工具：{name}")
    if len(actual_tools) < expect.min_tool_calls:
        failures.append(f"工具次数不足：期望 ≥{expect.min_tool_calls}，实际 {len(actual_tools)}")

    # 6) 步数
    if expect.max_steps is not None and run.steps > expect.max_steps:
        failures.append(f"步数超限：期望 ≤{expect.max_steps}，实际 {run.steps}")

    # 7) 产物
    if expect.require_image and not run.has_image:
        failures.append("缺少产物：没有生成图片")

    # Oracle 轨迹优先用 case.expected_tools（论文口径的"应该调哪些"），
    # 回退到 must_call_tools（老用例只写了后者）
    expected_tools = list(run.case.expected_tools) or list(expect.must_call_tools)
    precision, recall = tool_scores(actual_tools, expected_tools)
    missing = [name for name in expected_tools if name not in actual_tools]
    unexpected = [name for name in expect.must_not_call_tools if name in actual_tools]

    return CaseVerdict(
        case_id=run.case.id,
        category=run.case.category,
        passed=not failures,
        failures=failures,
        missing_tools=missing,
        unexpected_tools=unexpected,
        tools=list(actual_tools),
        tool_precision=precision,
        tool_recall=recall,
        steps=run.steps,
        status=run.status,
        answer=answer,
        has_image=run.has_image,
        latency_ms=run.latency_ms,
        tokens=run.tokens,
        prompt_tokens=run.prompt_tokens,
        completion_tokens=run.completion_tokens,
        cost=run.cost,
    )

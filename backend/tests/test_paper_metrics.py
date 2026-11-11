"""论文口径指标单测：SR / pass@1 / pass^k / Tool-F1 / 步数效率 / 成本。

判分与聚合是"数字的定义"，错了整张报告都在骗人，而且**看起来总是很合理**
（比如"成本为 0"曾经真的发生了）。所以这里对每个指标的**边界**都钉一次。
"""

from __future__ import annotations

import pytest

from app.evaluator.judge import CaseVerdict
from app.evaluator.paper_metrics import (
    TaskTrials,
    compute_bench,
    percentile,
    to_dict,
    tool_f1,
)
from app.evaluator.taskset import bench_cases


def verdict(
    *,
    passed: bool = True,
    steps: int = 2,
    latency_ms: float = 100.0,
    cost: float = 0.0001,
    tokens: int = 100,
    precision: float | None = None,
    recall: float | None = None,
    failures: list[str] | None = None,
) -> CaseVerdict:
    return CaseVerdict(
        case_id="t",
        category="qa",
        passed=passed,
        failures=failures or [],
        steps=steps,
        status="finished" if passed else "error",
        tool_precision=precision,
        tool_recall=recall,
        latency_ms=latency_ms,
        tokens=tokens,
        prompt_tokens=tokens * 4 // 5,
        completion_tokens=tokens // 5,
        cost=cost,
    )


def task(
    case_id: str,
    *,
    verdicts: list[CaseVerdict],
    category: str = "qa",
    difficulty: str = "medium",
    expected_tools: tuple[str, ...] = (),
    optimal_steps: int | None = 2,
) -> TaskTrials:
    return TaskTrials(
        case_id=case_id,
        category=category,
        difficulty=difficulty,
        verdicts=verdicts,
        expected_tools=expected_tools,
        optimal_steps=optimal_steps,
    )


# ---------------- 基础工具函数 ----------------


def test_percentile_interpolates() -> None:
    values = [10.0, 20.0, 30.0, 40.0]
    assert percentile(values, 0) == 10.0
    assert percentile(values, 50) == 25.0
    assert percentile(values, 100) == 40.0


def test_percentile_single_and_empty() -> None:
    assert percentile([5.0], 95) == 5.0
    assert percentile([], 95) == 0.0


def test_tool_f1_harmonic_mean() -> None:
    assert tool_f1(1.0, 1.0) == 1.0
    assert tool_f1(0.5, 1.0) == pytest.approx(2 * 0.5 * 1.0 / 1.5)
    # 任一为 None → 不计入（而不是当 0 算，那会把"没期望工具"的用例拖低）
    assert tool_f1(None, 1.0) is None
    assert tool_f1(0.0, 0.0) == 0.0


# ---------------- 单任务级 ----------------


def test_passed_all_requires_every_trial() -> None:
    flaky = task("a", verdicts=[verdict(passed=True), verdict(passed=False)])
    stable = task("b", verdicts=[verdict(passed=True), verdict(passed=True)])

    assert flaky.passed_first is True
    assert flaky.passed_all is False
    assert stable.passed_all is True


def test_step_efficiency_capped_at_one() -> None:
    # 用了 1 步完成最优 2 步的任务：不应超过 1.0（否则"更少步数"会被奖励成超分）
    assert task("a", verdicts=[verdict(steps=1)], optimal_steps=2).step_efficiency() == 1.0
    assert task("b", verdicts=[verdict(steps=4)], optimal_steps=2).step_efficiency() == 0.5


def test_step_efficiency_none_without_optimal() -> None:
    assert task("a", verdicts=[verdict()], optimal_steps=None).step_efficiency() is None


# ---------------- 聚合口径 ----------------


def test_micro_success_rate_vs_macro_pass_at_k() -> None:
    """★ micro 与 macro 不是一回事，混用会让结论反向。

    A：3 次里 2 次通过（首次成功）
    B：3 次里 2 次通过（首次失败）
    micro SR = 4/6 ≈ 0.667；pass@1 = 1/2 = 0.5；pass^k = 0
    """
    a = task("a", verdicts=[verdict(passed=True), verdict(passed=True), verdict(passed=False)])
    b = task("b", verdicts=[verdict(passed=False), verdict(passed=True), verdict(passed=True)])

    metrics = compute_bench([a, b], trials=3)

    assert metrics.n_runs == 6
    assert metrics.success_rate == pytest.approx(4 / 6)
    assert metrics.pass_at_1 == pytest.approx(0.5)
    assert metrics.pass_hat_k == 0.0
    assert metrics.reliability_gap == pytest.approx(0.5)


def test_reliable_tasks_have_zero_gap() -> None:
    a = task("a", verdicts=[verdict(passed=True)] * 3)
    metrics = compute_bench([a], trials=3)
    assert metrics.pass_at_1 == 1.0
    assert metrics.pass_hat_k == 1.0
    assert metrics.reliability_gap == 0.0


def test_irrelevance_detection_counts_unexpected_tool_calls() -> None:
    """expected_tools 为空的任务里，"乱调工具"会拉低 irrelevance。"""
    clean = task("a", verdicts=[verdict()], expected_tools=())
    dirty = task(
        "b",
        verdicts=[verdict(passed=False, failures=["多调工具：knowledge_search"])],
        expected_tools=(),
    )

    metrics = compute_bench([clean, dirty], trials=1)

    assert metrics.irrelevance_detection == pytest.approx(0.5)


def test_irrelevance_none_when_all_tasks_need_tools() -> None:
    need = task("a", verdicts=[verdict()], expected_tools=("current_time",))
    metrics = compute_bench([need], trials=1)
    assert metrics.irrelevance_detection is None


def test_cost_per_success_only_counts_passed_runs() -> None:
    ok = task("a", verdicts=[verdict(passed=True, cost=0.002)])
    bad = task("b", verdicts=[verdict(passed=False, cost=0.006)])

    metrics = compute_bench([ok, bad], trials=1)

    assert metrics.cost_per_task == pytest.approx(0.008 / 2)
    assert metrics.cost_per_success == pytest.approx(0.008 / 1)


def test_cost_per_success_none_when_nothing_passes() -> None:
    metrics = compute_bench([task("a", verdicts=[verdict(passed=False)])], trials=1)
    assert metrics.cost_per_success is None


def test_token_split_is_reported_separately() -> None:
    metrics = compute_bench([task("a", verdicts=[verdict(tokens=100)])], trials=1)
    assert metrics.avg_prompt_tokens == 80.0
    assert metrics.avg_completion_tokens == 20.0
    assert metrics.avg_tokens_per_task == 100.0


def test_slices_by_difficulty_and_category() -> None:
    easy = task("a", verdicts=[verdict()], difficulty="easy", category="qa")
    hard = task(
        "b", verdicts=[verdict(passed=False)], difficulty="hard", category="retrieval"
    )

    metrics = compute_bench([easy, hard], trials=1)

    assert metrics.by_difficulty["easy"].success_rate == 1.0
    assert metrics.by_difficulty["hard"].success_rate == 0.0
    assert metrics.by_category["retrieval"].success_rate == 0.0


def test_failure_counts_aggregated() -> None:
    metrics = compute_bench(
        [
            task("a", verdicts=[verdict(passed=False, failures=["缺少事实：637"])]),
            task("b", verdicts=[verdict(passed=False, failures=["缺少事实：1911"])]),
        ],
        trials=1,
    )
    assert metrics.failure_counts.get("missing_fact") == 2


def test_empty_input_is_safe() -> None:
    metrics = compute_bench([])
    assert metrics.n_tasks == 0
    assert metrics.success_rate == 0.0
    assert metrics.pass_hat_k == 0.0
    assert to_dict(metrics)["tasks"] == 0


# ---------------- 序列化 ----------------


def test_to_dict_rounds_and_keeps_optional_none() -> None:
    metrics = compute_bench([task("a", verdicts=[verdict()])], trials=1, model="m", config="c")
    payload = to_dict(metrics)

    assert payload["model"] == "m"
    assert payload["config"] == "c"
    assert payload["pass@1"] == 1.0
    assert payload["tool_f1"] is None  # 没有工具期望 → None（不是 0）
    assert "by_difficulty" in payload and "by_category" in payload


# ---------------- 任务集自身 ----------------


def test_taskset_is_balanced_and_has_oracle() -> None:
    cases = bench_cases()
    ids = [c.id for c in cases]
    assert len(ids) == len(set(ids)), "用例 id 必须唯一"

    # 三档难度都要有
    difficulties = {c.difficulty for c in cases}
    assert {"easy", "medium", "hard"} <= difficulties

    # 大多数任务要给出 Oracle 步数，否则算不出效率
    with_oracle = [c for c in cases if c.optimal_steps is not None]
    assert len(with_oracle) >= len(cases) - 2

    # 必须覆盖：检索、多步、鲁棒性、irrelevance
    categories = {c.category for c in cases}
    assert {"retrieval", "multi_step", "robustness", "irrelevance"} <= categories


def test_taskset_faults_cover_all_four_boundaries() -> None:
    faults = {c.fault for c in bench_cases() if c.fault}
    assert faults == {"rate_limit", "fatal_401", "stream_interrupt", "context_overflow"}


def test_tasks_expecting_error_have_no_answer_requirement() -> None:
    """预期失败的任务不应同时要求"答案包含 xxx"，否则永远判不出来。"""
    for case in bench_cases():
        if case.expect.expect_status == "error":
            assert not case.expect.must_contain, case.id
            assert not case.expect.must_contain_any, case.id

"""任务集自检（变异测试）：**每条断言都必须"能失败"**。

## 为什么需要这个

一个任务集最危险的状态不是"太难"，而是**看起来 100% 通过、其实什么都没测**。
H 迭代真的踩过一次：`img-1` 显示通过，但图一张没生成——因为断言只查了"答案里有图字"。

所以这里对**每条任务**做两件事：
1. 构造一个"应通过"的运行 → 必须判通过；
2. 逐项破坏一个维度（少事实 / 少工具 / 多调工具 / 超步数 / 状态不符）→ 该项必须能判失败。

如果某个破坏仍然"通过"，说明那条断言是装饰品，应当删掉或重写。
"""

from __future__ import annotations

import pytest

from app.evaluator.cases import EvalCase
from app.evaluator.judge import CaseRun, judge
from app.evaluator.taskset import bench_cases


def _satisfying_answer(case: EvalCase) -> str:
    facts = list(case.expect.must_contain)
    if case.expect.must_contain_any and not any(
        token in "".join(facts) for token in case.expect.must_contain_any
    ):
        facts.append(case.expect.must_contain_any[0])
    return "，".join(facts) if facts else "已完成"


def _passing_run(case: EvalCase) -> CaseRun:
    expect = case.expect
    tools = list(case.expected_tools or expect.must_call_tools)
    return CaseRun(
        case=case,
        answer=_satisfying_answer(case),
        status=expect.expect_status,
        tools=tools,
        steps=case.optimal_steps or 2,
        has_image=True,
        latency_ms=10.0,
        tokens=100,
    )


def test_every_case_can_pass() -> None:
    """先证"能通过"——否则后面的破坏测试没有意义（永远失败也抓不到东西）。"""
    for case in bench_cases():
        verdict = judge(_passing_run(case))
        assert verdict.passed, (case.id, verdict.failures)


def test_every_case_has_a_real_assertion() -> None:
    """禁止"空任务"：没有任何断言的用例等于凑数。"""
    for case in bench_cases():
        expect = case.expect
        has_assertion = any(
            (
                expect.must_contain,
                expect.must_contain_any,
                expect.must_not_contain,
                expect.must_call_tools,
                expect.must_not_call_tools,
                expect.require_image,
                expect.max_steps is not None,
                expect.expect_status != "finished",
            )
        )
        assert has_assertion, f"{case.id} 没有任何断言"


@pytest.mark.parametrize("case", bench_cases(), ids=lambda c: c.id)
def test_missing_tool_is_detected(case: EvalCase) -> None:
    if not (case.expected_tools or case.expect.must_call_tools):
        pytest.skip("该任务不要求工具")
    run = _passing_run(case)
    run.tools = []
    assert judge(run).passed is False


@pytest.mark.parametrize("case", bench_cases(), ids=lambda c: c.id)
def test_unexpected_tool_is_detected(case: EvalCase) -> None:
    if not case.expect.must_not_call_tools:
        pytest.skip("该任务不禁止工具")
    run = _passing_run(case)
    run.tools = [*run.tools, case.expect.must_not_call_tools[0]]
    assert judge(run).passed is False


@pytest.mark.parametrize("case", bench_cases(), ids=lambda c: c.id)
def test_missing_fact_is_detected(case: EvalCase) -> None:
    if not (case.expect.must_contain or case.expect.must_contain_any):
        pytest.skip("该任务不要求事实")
    run = _passing_run(case)
    run.answer = "这段话里什么关键事实都没有"
    # 防止"答案恰好包含必须词"造成的假通过：若仍通过则说明断言太弱
    assert judge(run).passed is False


@pytest.mark.parametrize("case", bench_cases(), ids=lambda c: c.id)
def test_excess_steps_is_detected(case: EvalCase) -> None:
    if case.expect.max_steps is None:
        pytest.skip("该任务无步数上限")
    run = _passing_run(case)
    run.steps = case.expect.max_steps + 3
    assert judge(run).passed is False


@pytest.mark.parametrize("case", bench_cases(), ids=lambda c: c.id)
def test_status_mismatch_is_detected(case: EvalCase) -> None:
    run = _passing_run(case)
    run.status = "aborted" if case.expect.expect_status != "aborted" else "finished"
    assert judge(run).passed is False


@pytest.mark.parametrize("case", bench_cases(), ids=lambda c: c.id)
def test_missing_image_is_detected(case: EvalCase) -> None:
    if not case.expect.require_image:
        pytest.skip("该任务不要求产物")
    run = _passing_run(case)
    run.has_image = False
    assert judge(run).passed is False


def test_taskset_covers_single_and_multi_step() -> None:
    """要能支撑"单 vs 多 agent"的消融：必须有真正多步、跨能力的任务。"""
    cases = bench_cases()
    multi = [c for c in cases if c.category == "multi_step"]
    assert len(multi) >= 3
    # 至少一条同时需要检索与图像（跨能力，才是多 agent 的战场）
    cross = [
        c for c in multi if "knowledge" in c.requires and "image" in c.requires
    ]
    assert cross, "缺少跨能力任务，无法论证多智能体的价值"

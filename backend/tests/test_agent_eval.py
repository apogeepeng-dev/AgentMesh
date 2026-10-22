"""Agent 评测框架单测：判分器（每种失败模式）+ 指标聚合 + 离线自检。

为什么要把判分器测得这么细：它是"成功率的定义"。判分错了，整张报告都在骗人，
而且很难被发现（数字看起来总是很合理）。所以这里对每一种失败归因都构造数据断言一次。
"""

from __future__ import annotations

from typing import Any

import pytest

from app.evaluator.agent_metrics import aggregate
from app.evaluator.cases import EvalCase, Expectation, builtin_cases, case_by_id
from app.evaluator.judge import CaseRun, judge, tool_scores
from app.evaluator.offline import ScriptedClient, answer_for, scripted_responses
from app.rag.vector_store import ScoredChunk  # noqa: F401  （保持导入路径稳定）


def _case(
    *,
    must_contain: tuple[str, ...] = (),
    must_not_contain: tuple[str, ...] = (),
    must_call: tuple[str, ...] = (),
    must_not_call: tuple[str, ...] = (),
    min_tool_calls: int = 0,
    max_steps: int | None = None,
    expect_status: str = "finished",
) -> EvalCase:
    return EvalCase(
        id="t-1",
        category="qa",
        goal="g",
        expect=Expectation(
            must_contain=must_contain,
            must_not_contain=must_not_contain,
            must_call_tools=must_call,
            must_not_call_tools=must_not_call,
            min_tool_calls=min_tool_calls,
            max_steps=max_steps,
            expect_status=expect_status,
        ),
    )


def _run(case: EvalCase, **kwargs: Any) -> CaseRun:
    defaults: dict[str, Any] = {
        "answer": "答案是 2",
        "status": "finished",
        "tools": [],
        "steps": 1,
    }
    defaults.update(kwargs)
    return CaseRun(case=case, **defaults)


# ---------------- 通过 / 各类失败 ----------------


def test_passes_when_all_expectations_met() -> None:
    verdict = judge(_run(_case(must_contain=("2",), max_steps=3)))

    assert verdict.passed is True
    assert verdict.failures == []
    assert verdict.failure_kind == "passed"


def test_fails_on_status_mismatch() -> None:
    verdict = judge(_run(_case(expect_status="finished"), status="aborted"))
    assert verdict.passed is False
    assert verdict.failure_kind == "status"


def test_fails_on_empty_answer() -> None:
    verdict = judge(_run(_case(), answer="   "))
    assert verdict.passed is False
    assert verdict.failure_kind == "empty_answer"


def test_fails_on_missing_fact() -> None:
    verdict = judge(_run(_case(must_contain=("600",)), answer="大概六百块吧"))
    assert verdict.passed is False
    assert verdict.failure_kind == "missing_fact"
    assert any("600" in failure for failure in verdict.failures)


def test_fact_match_is_case_and_space_insensitive() -> None:
    verdict = judge(_run(_case(must_contain=("600 元",)), answer="上限是 600元/晚"))
    assert verdict.passed is True


def test_fails_on_forbidden_phrase() -> None:
    """知识库里没有的内容：模型编出奖项就算失败。"""
    verdict = judge(
        _run(_case(must_not_contain=("一等奖",)), answer="年会设一等奖一名")
    )
    assert verdict.passed is False
    assert verdict.failure_kind == "forbidden_phrase"


def test_fails_on_missing_artifact() -> None:
    """只要求"答案里有图"是不够的：必须真的产出一张图。"""
    case = EvalCase(
        id="img-x",
        category="image",
        goal="画猫",
        expect=Expectation(must_contain=("图",), require_image=True),
    )
    verdict = judge(_run(case, answer="图片已生成", has_image=False))
    assert verdict.passed is False
    assert verdict.failure_kind == "missing_artifact"


def test_passes_when_artifact_present() -> None:
    case = EvalCase(
        id="img-y",
        category="image",
        goal="画猫",
        expect=Expectation(must_contain=("图",), require_image=True),
    )
    verdict = judge(_run(case, answer="图片已生成", has_image=True))
    assert verdict.passed is True


def test_must_contain_any_is_or_group() -> None:
    """OR 组：测"是否承认没找到"，不是"必须用哪个词承认"。"""
    case = EvalCase(
        id="kb-x",
        category="knowledge",
        goal="g",
        expect=Expectation(must_contain_any=("未找到", "没有找到")),
    )
    assert judge(_run(case, answer="知识库里没有找到相关规则")).passed is True
    assert judge(_run(case, answer="年会设特等奖一名")).passed is False


def test_fails_on_missing_required_tool() -> None:
    verdict = judge(_run(_case(must_call=("knowledge_search",)), tools=[]))
    assert verdict.passed is False
    assert verdict.failure_kind == "missing_tool"


def test_fails_when_unexpected_tool_called() -> None:
    verdict = judge(
        _run(_case(must_not_call=("knowledge_search",)), tools=["knowledge_search"])
    )
    assert verdict.passed is False
    assert verdict.failure_kind == "unexpected_tool"


def test_fails_on_tool_count_below_minimum() -> None:
    verdict = judge(_run(_case(min_tool_calls=2), tools=["knowledge_search"]))
    assert verdict.passed is False
    assert verdict.failure_kind == "tool_count"


def test_fails_on_too_many_steps() -> None:
    """步数上限是硬约束：绕圈就是烧钱。"""
    verdict = judge(_run(_case(max_steps=2), steps=5))
    assert verdict.passed is False
    assert verdict.failure_kind == "too_many_steps"


def test_runner_error_dominates() -> None:
    verdict = judge(_run(_case(), error="model 500"))
    assert verdict.passed is False
    assert verdict.failure_kind == "runner_error"


def test_aborted_case_can_pass() -> None:
    verdict = judge(_run(_case(expect_status="aborted"), status="aborted", answer="已停止"))
    assert verdict.passed is True


# ---------------- 工具 precision / recall ----------------


def test_tool_scores_empty_expectation() -> None:
    assert tool_scores([], []) == (None, None)


def test_tool_scores_perfect_match() -> None:
    precision, recall = tool_scores(["a", "b"], ["a", "b"])
    assert precision == 1.0
    assert recall == 1.0


def test_tool_scores_extra_calls_hurt_precision_only() -> None:
    precision, recall = tool_scores(["a", "b", "c"], ["a"])
    assert precision == pytest.approx(1 / 3)
    assert recall == 1.0


def test_tool_scores_repeated_call_does_not_improve_precision() -> None:
    """同一个工具调两次不算"更准确"，只算更贵——按集合算。"""
    precision, recall = tool_scores(["a", "a", "a"], ["a"])
    assert precision == 1.0
    assert recall == 1.0


def test_tool_scores_missing_hurts_recall_only() -> None:
    precision, recall = tool_scores(["a"], ["a", "b"])
    assert precision == 1.0
    assert recall == 0.5


# ---------------- 指标聚合 ----------------


def test_aggregate_counts_failures_and_categories() -> None:
    ok = judge(_run(_case(must_contain=("2",))))
    bad = judge(_run(_case(must_contain=("600",)), answer="不知道"))

    metrics = aggregate([ok, bad])

    assert metrics.total == 2
    assert metrics.passed == 1
    assert metrics.pass_rate == 0.5
    assert metrics.failure_counts == {"missing_fact": 1}
    assert metrics.by_category["qa"] == (1, 2)


def test_aggregate_empty_is_safe() -> None:
    metrics = aggregate([])
    assert metrics.total == 0
    assert metrics.pass_rate == 0.0


# ---------------- 用例集自身 ----------------


def test_builtin_cases_have_unique_ids_and_expectations() -> None:
    cases = builtin_cases()
    ids = [case.id for case in cases]
    assert len(ids) == len(set(ids))
    # 至少有一条带 must_contain、一条带 must_call_tools、一条控制用例
    assert any(case.expect.must_contain for case in cases)
    assert any(case.expect.must_call_tools for case in cases)
    assert any(case.category == "control" for case in cases)


def test_case_by_id() -> None:
    cases = builtin_cases()
    assert case_by_id(cases, cases[0].id) is cases[0]
    assert case_by_id(cases, "nope") is None


def test_offline_answer_satisfies_expectation() -> None:
    """离线脚本生成的答案必须能通过它自己的用例（否则就是脚本写错了）。"""
    for case in builtin_cases():
        answer = answer_for(case)
        for token in case.expect.must_contain:
            assert token.lower() in answer.lower().replace(" ", ""), (case.id, token)
        for token in case.expect.must_not_contain:
            assert token.lower() not in answer.lower(), (case.id, token)


async def test_scripted_client_advances_one_chunk_per_call() -> None:
    """离线客户端每次 ``stream_chat`` 产出一个脚本片——这正对应 Agent 的一轮思考。

    （第一版测试以为一次调用会吐完整个脚本，据此断言"最后一个 chunk 带
    finish_reason"，结果失败了。契约是"每次调用 = 模型的一轮响应"。）
    """
    case = builtin_cases()[0]  # qa-1：无工具 → [正文, 收尾]
    client = ScriptedClient(scripted_responses(case))

    first = [chunk async for chunk in client.stream_chat({"messages": []})]
    second = [chunk async for chunk in client.stream_chat({"messages": []})]

    assert client.supports_streaming is True
    assert len(first) == 1
    assert first[0]["choices"][0]["delta"].get("content")
    assert second[0]["choices"][0]["finish_reason"] == "stop"


async def test_scripted_client_falls_back_when_script_exhausted() -> None:
    """脚本用尽不能抛错——否则会把"脚本不够"误判成模型失败。"""
    client = ScriptedClient([])
    chunks = [chunk async for chunk in client.stream_chat({"messages": []})]
    assert chunks and chunks[0]["choices"][0]["delta"].get("content")

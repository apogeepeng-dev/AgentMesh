"""Agent 评测指标聚合（对应 PROJECT_PLAN §26）。

与 ``metrics.py`` 里旧的 ``compute_metrics`` 区别：
旧版把 ``Trace.success``（"有 final_answer 就算成功"）当成功率；
这里用的是 :mod:`app.evaluator.judge` 的判分结论，并额外统计**失败归因**——
只有知道"失败都出在哪一类"，改提示词/改工具才有方向。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from app.evaluator.judge import CaseVerdict


@dataclass
class AgentEvalMetrics:
    """一次 Agent 评测的汇总指标。"""

    total: int = 0
    passed: int = 0
    skipped: int = 0
    pass_rate: float = 0.0
    #: 工具调用 precision / recall 的均值（只统计有期望工具的用例）
    tool_precision: float | None = None
    tool_recall: float | None = None
    avg_steps: float = 0.0
    avg_latency_ms: float = 0.0
    avg_tokens: float = 0.0
    avg_cost: float = 0.0
    #: 失败归因计数（passed 之外的主因）
    failure_counts: dict[str, int] = field(default_factory=dict)
    #: 分类通过率（类别 → (通过, 总数)）
    by_category: dict[str, tuple[int, int]] = field(default_factory=dict)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def aggregate(verdicts: list[CaseVerdict]) -> AgentEvalMetrics:
    """把逐用例结论聚合成总览。"""
    total = len(verdicts)
    if total == 0:
        return AgentEvalMetrics()

    passed = sum(1 for v in verdicts if v.passed)
    precisions = [v.tool_precision for v in verdicts if v.tool_precision is not None]
    recalls = [v.tool_recall for v in verdicts if v.tool_recall is not None]

    kinds = Counter(v.failure_kind for v in verdicts if not v.passed)
    by_category: dict[str, list[int]] = {}
    for verdict in verdicts:
        bucket = by_category.setdefault(verdict.category, [0, 0])
        bucket[1] += 1
        if verdict.passed:
            bucket[0] += 1

    return AgentEvalMetrics(
        total=total,
        passed=passed,
        pass_rate=passed / total,
        tool_precision=_mean([float(p) for p in precisions]),
        tool_recall=_mean([float(r) for r in recalls]),
        avg_steps=_mean([float(v.steps) for v in verdicts]) or 0.0,
        avg_latency_ms=(
            _mean([float(v.latency_ms) for v in verdicts if v.latency_ms is not None]) or 0.0
        ),
        avg_tokens=_mean([float(v.tokens) for v in verdicts]) or 0.0,
        avg_cost=_mean([float(v.cost) for v in verdicts]) or 0.0,
        failure_counts=dict(kinds),
        by_category={k: (v[0], v[1]) for k, v in by_category.items()},
    )

"""评测图表测试。

图表最容易出的两类事故：
    1. **中文渲染成方框**（matplotlib 默认字体不含 CJK）——所以字体探测必须有兜底；
    2. **图根本没生成**（无显示环境、路径不存在、数据缺字段）——所以要断言文件真的落盘。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from app.evaluator.chart import (
    Labels,
    resolve_cjk_font,
    save_comparison_chart,
    save_overall_chart,
    summarise_hits,
)
from app.evaluator.retrieval_metrics import RetrievalMetrics

pytest.importorskip("matplotlib")


@dataclass
class _FakeResult:
    metrics: RetrievalMetrics
    config: dict
    cases: list
    by_k: dict[int, RetrievalMetrics]

    @property
    def metrics_by_k(self) -> dict[int, RetrievalMetrics]:
        return self.by_k

    def failed_cases(self) -> list:
        return self.cases


def _metrics(recall: float = 0.7917) -> RetrievalMetrics:
    return RetrievalMetrics(
        k=5,
        total_queries=24,
        recall_at_k=recall,
        mrr=0.5590,
        ndcg_at_k=0.6173,
        hit_rate=recall,
    )


def _result(recall: float = 0.7917) -> _FakeResult:
    metrics = _metrics(recall)
    return _FakeResult(
        metrics=metrics,
        config={
            "corpus_docs": 5,
            "corpus_chunks": 476,
            "embedder": "bge-m3",
            "chunking": "fixed",
            "max_tokens": 400,
            "vector_store": "memory",
            "chance_recall": {1: 0.0021, 3: 0.0063, 5: 0.0105},
        },
        cases=[object()] * 5,
        by_k={1: metrics, 3: metrics, 5: metrics},
    )


def test_labels_switch_language_by_font_availability() -> None:
    assert Labels(cjk=True).get("指标值", "value") == "指标值"
    assert Labels(cjk=False).get("指标值", "value") == "value"


def test_resolve_cjk_font_returns_name_or_none() -> None:
    """有些环境没有任何中文字体，必须允许返回 None（调用方退回英文标签）。"""
    font = resolve_cjk_font()

    assert font is None or isinstance(font, str)


def test_summarise_hits_uses_exact_counts_not_recall() -> None:
    """回归：早期版本用 ``Recall × 查询数`` 当"完全命中数"，并把部分覆盖算成完全覆盖。

    这里构造 4 条查询：2 条完全覆盖、1 条只覆盖一半、1 条完全未命中。
    Recall = (1+1+0.5+0)/4 = 0.625，HitRate = 3/4 = 0.75。
    正确分类必须是 2/1/1——若按 ``Recall × 4 = 2.5 → 2`` 会把"部分覆盖"错算进"完全覆盖"。
    """
    result = _result()
    result.metrics = RetrievalMetrics(
        k=5, total_queries=4, recall_at_k=0.625, mrr=0.5, ndcg_at_k=0.6, hit_rate=0.75
    )
    result.cases = [object(), object()]  # 2 条未完全命中（含那条部分覆盖的）

    summary = summarise_hits(result)

    assert (summary.fully, summary.partial, summary.zero) == (2, 1, 1)
    assert summary.total == 4


def test_summarise_hits_all_fully_covered() -> None:
    result = _result()
    result.metrics = RetrievalMetrics(
        k=5, total_queries=10, recall_at_k=1.0, mrr=1.0, ndcg_at_k=1.0, hit_rate=1.0
    )
    result.cases = []

    summary = summarise_hits(result)

    assert (summary.fully, summary.partial, summary.zero) == (10, 0, 0)


def test_summarise_hits_all_missed() -> None:
    result = _result()
    result.metrics = RetrievalMetrics(
        k=5, total_queries=6, recall_at_k=0.0, mrr=0.0, ndcg_at_k=0.0, hit_rate=0.0
    )
    result.cases = [object()] * 6

    summary = summarise_hits(result)

    assert (summary.fully, summary.partial, summary.zero) == (0, 0, 6)


def test_hit_summary_sizes_never_empty() -> None:
    """全 0 时给饼图一个占位，避免 matplotlib 抛异常。"""
    from app.evaluator.chart import HitSummary

    assert HitSummary(0, 0, 0).sizes() == [1]


def test_save_overall_chart_writes_png(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "overall.png"

    written = save_overall_chart(_result(), target)

    assert written == target
    assert target.is_file()
    assert target.stat().st_size > 5000  # 不是空图
    assert target.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"  # PNG 魔数


def test_save_overall_chart_handles_zero_chance(tmp_path: Path) -> None:
    """没有随机基线数据时不能画参考线，也不能崩。"""
    result = _result()
    result.config["chance_recall"] = {}

    written = save_overall_chart(result, tmp_path / "no_chance.png")

    assert written.is_file()


def test_save_overall_chart_without_sweep(tmp_path: Path) -> None:
    result = _result()
    result.by_k = {}

    written = save_overall_chart(result, tmp_path / "no_sweep.png")

    assert written.is_file()


def test_save_comparison_chart_writes_png(tmp_path: Path) -> None:
    rows = [
        {
            "key": "baseline",
            "recall1": 0.1250,
            "recall3": 0.2083,
            "recall5": 0.2917,
            "mrr": 0.1806,
            "ndcg": 0.2080,
            "hit": 0.2917,
            "chance5": 0.0105,
        },
        {
            "key": "bge-fixed",
            "recall1": 0.4167,
            "recall3": 0.6667,
            "recall5": 0.7917,
            "mrr": 0.5590,
            "ndcg": 0.6173,
            "hit": 0.7917,
            "chance5": 0.0105,
        },
    ]

    target = save_comparison_chart(rows, tmp_path / "compare.png", k=5)

    assert target.is_file()
    assert target.stat().st_size > 5000


def test_save_comparison_chart_with_single_config(tmp_path: Path) -> None:
    """只有一个配置时也要出图（不能让分组宽度算成 0）。"""
    rows = [
        {
            "key": "only",
            "recall1": 0.4,
            "recall3": 0.6,
            "recall5": 0.8,
            "mrr": 0.5,
            "ndcg": 0.6,
            "hit": 0.8,
            "chance5": 0.01,
        }
    ]

    assert save_comparison_chart(rows, tmp_path / "one.png", k=5).is_file()

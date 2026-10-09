"""控制台呈现测试。

渲染需要单测的理由：表格对齐与条形长度是"看得见但对不齐就废"的东西，
而且中日韩字符宽度处理最容易出错。
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.evaluator.console_report import (
    display_width,
    pad,
    render_bar,
    render_bars,
    render_overall,
    render_table,
)
from app.evaluator.retrieval_metrics import RetrievalMetrics


def test_display_width_counts_cjk_as_two() -> None:
    assert display_width("abc") == 3
    assert display_width("供应商") == 6
    assert display_width("a供应b") == 6


def test_pad_aligns_by_display_width() -> None:
    assert pad("供应商", 8) == "供应商  "
    assert pad("ab", 6) == "ab    "
    assert pad("ab", 4, align="right") == "  ab"
    assert pad("过长文本内容", 2) == "过长文本内容"  # 超出宽度不截断


def test_render_table_lines_have_equal_display_width() -> None:
    table = render_table(["指标", "值"], [["Recall@5", "0.7917"], ["MRR", "0.5590"]])

    widths = {display_width(line) for line in table.splitlines()}
    assert len(widths) == 1, f"各行列宽不一致：{widths}"


def test_render_bar_scales_and_clamps() -> None:
    full = render_bar("Recall@5", 1.0, width=10)
    empty = render_bar("Recall@5", 0.0, width=10)
    half = render_bar("Recall@5", 0.5, width=10)

    assert full.count("█") == 10 and full.count("░") == 0
    assert empty.count("█") == 0 and empty.count("░") == 10
    assert half.count("█") == 5
    # 超出 ceiling 的值必须被截断成满格，而不是画出超长条
    assert render_bar("x", 2.0, width=10).count("█") == 10


def test_render_bar_handles_zero_ceiling() -> None:
    assert render_bar("x", 0.5, ceiling=0.0, width=10).count("█") == 0


def test_render_bars_keeps_bars_aligned() -> None:
    bars = render_bars([("Recall@5", 0.8), ("随机基线@5", 0.1)], label_width=12).splitlines()

    # 注意用**显示宽度**比较：中英混排标签的字符下标天然不同，
    # 但终端里占的列数必须一致。
    positions = {display_width(line[: line.index("█")]) for line in bars}
    assert len(positions) == 1, f"条形起点（显示列）不一致：{positions}"


def test_tiny_value_renders_no_blocks() -> None:
    """0.01/满格 1.0 按比例四舍五入为 0 格——不能为了好看把它画成非零。"""
    assert render_bar("随机基线@5", 0.01, width=28).count("█") == 0


# ---------------------------------------------------------------- 总览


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


def _result(recall: float = 0.7917, chance: float = 0.0105, *, sweep: bool = True) -> _FakeResult:
    metrics = RetrievalMetrics(
        k=5,
        total_queries=24,
        recall_at_k=recall,
        mrr=0.5590,
        ndcg_at_k=0.6173,
        hit_rate=recall,
    )
    return _FakeResult(
        metrics=metrics,
        config={
            "corpus_docs": 5,
            "corpus_chunks": 476,
            "embedder": "bge-m3",
            "chunking": "fixed",
            "max_tokens": 400,
            "vector_store": "memory",
            "chance_recall": {1: 0.0021, 3: 0.0063, 5: chance},
        },
        cases=[object()] * 5,
        by_k={1: metrics, 3: metrics, 5: metrics} if sweep else {},
    )


def test_render_overall_contains_table_and_chart() -> None:
    text = render_overall(_result(), title="检索评测结果（real 语料）")

    assert "检索评测结果（real 语料）" in text
    assert "Recall@5" in text and "0.7917" in text
    assert "随机基线@5" in text and "0.0105" in text
    assert "条形图" in text
    assert "█" in text


def test_render_overall_warns_when_close_to_chance() -> None:
    """指标接近随机基线时要显式告警——这是避免"虚高数字自欺"的护栏。"""
    text = render_overall(_result(recall=0.012, chance=0.0105))

    assert "区分度不足" in text


def test_render_overall_does_not_warn_when_clearly_above_chance() -> None:
    assert "区分度不足" not in render_overall(_result())


def test_render_overall_is_stable_without_sweep() -> None:
    """缺少多 k 数据时也不能抛异常（合成/桩数据常见）。"""
    text = render_overall(_result(sweep=False))

    assert "Recall@1" in text  # 缺失时按 0 呈现，而不是崩


@pytest.mark.parametrize("value", [0.0, 0.5, 1.0])
def test_bar_width_is_constant(value: float) -> None:
    line = render_bar("指标", value, width=20)
    assert line.count("█") + line.count("░") == 20

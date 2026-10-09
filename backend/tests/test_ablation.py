"""消融实验产物测试（对比表 + 性能图）。

这里有一个必须锁住的回归：出图代码曾把**显示标签**（`R@1`）当成**字段名**（`recall1`）
去索引字典，直接 KeyError——但崩溃发生在测量之后、落盘之前，导致 3 分钟的测量结果全丢。
所以本文件既测渲染，也测"结果先落盘"这一顺序性要求。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.evaluator.chart import save_ablation_chart
from scripts.run_ablation import _merge_rows, _row_from_result, _write_rows, render_ablation_table

pytest.importorskip("matplotlib")


def _row(
    key: str,
    *,
    recall1: float,
    recall3: float,
    recall5: float,
    mrr: float,
    ndcg: float,
    hit: float,
    failed: int = 10,
) -> dict:
    return {
        "key": key,
        "title": key,
        "recall1": recall1,
        "recall3": recall3,
        "recall5": recall5,
        "mrr": mrr,
        "ndcg": ndcg,
        "hit": hit,
        "chance5": 0.0105,
        "failed": failed,
        "seconds": 30.0,
        "chunks": 476,
    }


_BASE = _row(
    "baseline", recall1=0.5171, recall3=0.7393, recall5=0.8376, mrr=0.6376,
    ndcg=0.7358, hit=0.8376, failed=38,
)
_RERANK = _row(
    "rerank", recall1=0.7000, recall3=0.8000, recall5=0.8376, mrr=0.7500,
    ndcg=0.8200, hit=0.8376, failed=38,
)
_HYBRID = _row(
    "hybrid", recall1=0.6239, recall3=0.8675, recall5=0.9316, mrr=0.7488,
    ndcg=0.8427, hit=0.9316, failed=16,
)
_BOTH = _row(
    "hybrid_rerank", recall1=0.7900, recall3=0.9000, recall5=0.9316, mrr=0.8600,
    ndcg=0.9100, hit=0.9316, failed=16,
)


def test_ablation_table_reports_absolute_values() -> None:
    table = render_ablation_table([_BASE, _HYBRID], k=5, candidate_k=20)

    assert "0.8376" in table and "0.9316" in table
    assert "Recall@5" in table and "nDCG" in table


def test_ablation_table_reports_deltas_in_points() -> None:
    table = render_ablation_table([_BASE, _HYBRID], k=5, candidate_k=20)

    # 0.9316 - 0.8376 = 9.4 个百分点
    assert "+9.40" in table


def test_ablation_table_omits_interaction_when_arms_missing() -> None:
    """只跑了两条臂时不应出现交互效应段落（否则会算出无意义的数）。"""
    table = render_ablation_table([_BASE, _HYBRID], k=5, candidate_k=20)

    assert "交互效应" not in table


def test_ablation_table_includes_interaction_with_all_arms() -> None:
    table = render_ablation_table([_BASE, _RERANK, _HYBRID, _BOTH], k=5, candidate_k=20)

    assert "交互效应" in table
    # 重排对 Recall@5 的增益应为 0（重排只改顺序、不改候选集）
    assert "| Recall@5 | +0.00 |" in table


def test_ablation_table_explains_rerank_also_affects_recall_when_pool_exceeds_k() -> None:
    """回归：说明文字必须区分「召回池 > k」与「召回池 == k」。

    最初这里写的是"重排只改顺序、Recall@k 不应变化"，但本轮实测
    `+重排` 的 Recall@5 从 0.8376 涨到 0.9188——因为召回池 20 > k=5 时，
    重排是"从 20 条里重新挑 5 条"，本来就会提升召回。说法已改正。
    """
    table = render_ablation_table([_BASE, _RERANK], k=5, candidate_k=20)

    assert "召回池 20 > k=5" in table
    assert "也会上升" in table
    assert "重排只改顺序" not in table  # 旧说法必须消失，避免与实际数据矛盾


def test_ablation_chart_writes_png_with_all_arms(tmp_path: Path) -> None:
    """回归：曾经把显示标签当字段名索引，出图直接 KeyError，测量数据全丢。"""
    target = save_ablation_chart(
        [_BASE, _RERANK, _HYBRID, _BOTH], tmp_path / "ablation.png", k=5, candidate_k=20
    )

    assert target.is_file()
    assert target.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_ablation_chart_handles_baseline_only(tmp_path: Path) -> None:
    """只有基线（没有对照臂）时也必须能出图。"""
    target = save_ablation_chart([_BASE], tmp_path / "single.png", k=5, candidate_k=20)

    assert target.is_file()


def test_ablation_chart_handles_zero_chance(tmp_path: Path) -> None:
    row = dict(_BASE)
    row["chance5"] = 0.0

    assert save_ablation_chart([row, _HYBRID], tmp_path / "no_chance.png", k=5).is_file()


def test_ablation_chart_rejects_empty_rows(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="没有实验数据"):
        save_ablation_chart([], tmp_path / "empty.png", k=5)


def test_merge_rows_prefers_later_group_and_keeps_arm_order() -> None:
    """合并用于"断网后补齐剩下几条臂"，顺序必须稳定为 ARMS 定义顺序。"""
    merged = _merge_rows([_BASE, _HYBRID], [_RERANK])

    assert [row["key"] for row in merged] == ["baseline", "rerank", "hybrid"]


def test_merge_rows_later_group_overrides_same_key() -> None:
    updated = dict(_BASE)
    updated["recall1"] = 0.9999

    merged = _merge_rows([_BASE], [updated])

    assert len(merged) == 1
    assert merged[0]["recall1"] == 0.9999


def test_write_rows_persists_before_rendering(tmp_path: Path) -> None:
    """顺序性要求：测量结果必须先落盘，渲染再出错也不丢数据。"""
    path = tmp_path / "rows.json"
    _write_rows([_BASE, _HYBRID], path)

    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert [row["key"] for row in loaded] == ["baseline", "hybrid"]


def test_row_from_result_extracts_all_metric_fields() -> None:
    """字段名必须与渲染侧一致——不一致就是上面那个崩溃的同类问题。"""
    from app.evaluator.retrieval_metrics import RetrievalMetrics
    from scripts.run_ablation import Arm

    metrics = RetrievalMetrics(
        k=5, total_queries=10, recall_at_k=0.8, mrr=0.6, ndcg_at_k=0.7, hit_rate=0.9
    )

    class _Result:
        def __init__(self) -> None:
            self.metrics = metrics
            self.metrics_by_k = {1: metrics, 3: metrics, 5: metrics}
            self.config = {"corpus_chunks": 476, "chance_recall": {5: 0.0105}}

        def failed_cases(self) -> list:
            return [object(), object()]

    row = _row_from_result(Arm("baseline", "基线", sparse=False, rerank=False), _Result(), 12.0)

    assert row["recall1"] == 0.8
    assert row["recall5"] == 0.8
    assert row["hit"] == 0.9
    assert row["failed"] == 2
    assert row["chunks"] == 476
    assert set(row) >= {
        "key", "title", "recall1", "recall3", "recall5", "mrr", "ndcg", "hit", "chance5",
        "failed", "seconds", "chunks",
    }

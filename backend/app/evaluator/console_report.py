"""控制台结果呈现：总览表 + 条形图（不落盘任何文件）。

**为什么单独成模块**：需求是"评测结果直接在终端看，不要生成一堆文档"。
把渲染逻辑抽出来有两个好处：
    1. `run_eval.py` 与 `run_eval_suite.py` 复用同一套输出，口径不会漂移；
    2. 渲染可单测（表格对齐、条形长度、边界值），不必真的跑一次评测。

**为什么需要 display_width**：中文字符在终端占 2 个字符宽，直接用 ``len()``
做 ``ljust`` 会让表格参差不齐。
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from typing import Any

_BAR_FULL = "█"
_BAR_EMPTY = "░"
DEFAULT_BAR_WIDTH = 28


def display_width(text: str) -> int:
    """按终端显示宽度计算长度（全角/宽字符算 2）。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def pad(text: str, width: int, *, align: str = "left") -> str:
    """按显示宽度补空格。"""
    padding = max(0, width - display_width(text))
    return (" " * padding + text) if align == "right" else (text + " " * padding)


def render_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    """渲染等宽文本表格（按显示宽度对齐）。"""
    cells = [[str(value) for value in row] for row in rows]
    widths: list[int] = []
    for index in range(len(headers)):
        column = [display_width(headers[index])] + [
            display_width(row[index]) for row in cells
        ]
        widths.append(max(column))
    lines = ["  ".join(pad(h, widths[i]) for i, h in enumerate(headers))]
    lines.append("  ".join("-" * widths[i] for i in range(len(headers))))
    for row in cells:
        lines.append("  ".join(pad(row[i], widths[i]) for i in range(len(headers))))
    return "\n".join(lines)


def render_bar(
    label: str,
    value: float,
    *,
    ceiling: float = 1.0,
    width: int = DEFAULT_BAR_WIDTH,
    label_width: int = 12,
) -> str:
    """渲染一行条形图。``ceiling`` 为满格对应的值。"""
    ratio = 0.0 if ceiling <= 0 else max(0.0, min(1.0, value / ceiling))
    filled = int(round(ratio * width))
    bar = _BAR_FULL * filled + _BAR_EMPTY * (width - filled)
    return f"{pad(label, label_width)}{bar}  {value:.4f}"


def render_bars(
    items: Sequence[tuple[str, float]],
    *,
    ceiling: float = 1.0,
    label_width: int = 12,
) -> str:
    """渲染多行条形图。"""
    return "\n".join(
        render_bar(label, value, ceiling=ceiling, label_width=label_width)
        for label, value in items
    )


def render_overall(result: Any, *, title: str = "检索评测结果") -> str:
    """渲染一次评测的总览：一张总表 + 一张条形图。

    只呈现**总体指标**，不展开分类指标与逐查询明细——那些要细看时再用
    ``--report`` 生成完整 Markdown 报告。
    """
    metrics = result.metrics
    config = result.config
    k = metrics.k
    chance = (config.get("chance_recall") or {}).get(k, 0.0)
    by_k = getattr(result, "metrics_by_k", {}) or {}

    def recall_at(depth: int) -> float:
        item = by_k.get(depth)
        return float(item.recall_at_k) if item is not None else 0.0

    lines: list[str] = [
        f"===== {title} =====",
        "",
        render_table(
            ["项目", "值"],
            [
                ["语料", f"{config.get('corpus_docs')} 篇 / {config.get('corpus_chunks')} 块"],
                ["用例数", metrics.total_queries],
                ["Embedding", str(config.get("embedder", "-"))],
                ["切块", f"{config.get('chunking', '-')} (max_tokens={config.get('max_tokens')})"],
                ["向量库", str(config.get("vector_store", "-"))],
                ["主口径 k", k],
            ],
        ),
        "",
        render_table(
            ["指标", "值", "说明"],
            [
                [
                    f"Recall@{k}",
                    f"{metrics.recall_at_k:.4f}",
                    "命中的标注片段占比",
                ],
                ["MRR", f"{metrics.mrr:.4f}", "首个命中的排名倒数"],
                [f"nDCG@{k}", f"{metrics.ndcg_at_k:.4f}", "排序质量"],
                [f"HitRate@{k}", f"{metrics.hit_rate:.4f}", "至少命中一条的查询占比"],
                [f"随机基线@{k}", f"{chance:.4f}", "低于此值等于没有区分度"],
                [
                    "未完全命中",
                    f"{len(result.failed_cases())}/{metrics.total_queries}",
                    "加 --report 看明细",
                ],
            ],
        ),
        "",
        "条形图（相对 1.0 满格）",
        render_bars(
            [
                ("Recall@1", recall_at(1)),
                ("Recall@3", recall_at(3)),
                (f"Recall@{k}", metrics.recall_at_k),
                ("MRR", metrics.mrr),
                (f"nDCG@{k}", metrics.ndcg_at_k),
                (f"HitRate@{k}", metrics.hit_rate),
                (f"随机基线@{k}", chance),
            ]
        ),
    ]

    if chance > 0 and metrics.recall_at_k < chance * 1.5:
        lines += ["", f"⚠️ Recall@{k} 与随机基线（{chance:.4f}）接近，该数字区分度不足。"]
    return "\n".join(lines)

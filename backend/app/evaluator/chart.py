"""评测结果图表：输出 PNG，而不是在控制台打印。

**为什么必须显式处理中文字体**：matplotlib 的默认字体不含 CJK，中文标签会渲染成
方框（豆腐块）。这里按候选列表探测系统已装字体；**一个都找不到时退回英文标签并告警**——
宁可标签是英文，也不能交出一张满是方框的图。

**图的设计原则**（按要求"不要分得很细"）：
    - 单次评测：一张图讲两件事——① 六个总体指标的条形图（附随机基线参考线）
      ② 命中/未命中的环形图；
    - 多次对照：一张分组条形图，横轴是指标、每组柱是一个配置。
不画分类指标、不画逐查询明细——那些要细看时用 ``--report`` 生成 Markdown。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CJK_FONT_CANDIDATES = (
    "Microsoft YaHei",
    "SimHei",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "PingFang SC",
    "Hiragino Sans GB",
    "WenQuanYi Zen Hei",
)

_BAR_COLOR = "#4C78A8"
_CHANCE_COLOR = "#E45756"
_HIT_COLOR = "#54A24B"
_PARTIAL_COLOR = "#F58518"
_MISS_COLOR = "#BAB0AC"


@dataclass(frozen=True)
class Labels:
    """图内标签（按字体可用性在中英之间切换）。"""

    cjk: bool

    def get(self, zh: str, en: str) -> str:
        return zh if self.cjk else en


def resolve_cjk_font() -> str | None:
    """返回系统里可用的第一个中文字体名；没有则 None。"""
    try:
        from matplotlib import font_manager
    except ImportError:  # pragma: no cover - 缺依赖时由调用方给出提示
        return None
    installed = {font.name for font in font_manager.fontManager.ttflist}
    for candidate in CJK_FONT_CANDIDATES:
        if candidate in installed:
            return candidate
    return None


def configure_fonts() -> Labels:
    """配置 matplotlib 字体；返回该用中文还是英文标签。"""
    import matplotlib

    font = resolve_cjk_font()
    if font is None:
        matplotlib.rcParams["font.sans-serif"] = ["DejaVu Sans"]
        return Labels(cjk=False)
    matplotlib.rcParams["font.sans-serif"] = [font, "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False  # 负号用 ASCII，避免缺字形
    return Labels(cjk=True)


def _import_pyplot() -> Any:
    import matplotlib

    matplotlib.use("Agg")  # 无显示环境（CI/服务器）也能出图
    import matplotlib.pyplot as plt

    return plt


@dataclass(frozen=True)
class HitSummary:
    """按"标注覆盖程度"对查询做的**精确计数**三分。

    三类互斥且穷尽，``fully + partial + zero == 查询总数``。
    """

    fully: int  # 该查询的全部标注都被 top-k 覆盖
    partial: int  # 覆盖了一部分（既有命中的也有漏掉的）
    zero: int  # top-k 里一条相关 chunk 都没有

    @property
    def total(self) -> int:
        return self.fully + self.partial + self.zero

    def sizes(self) -> list[int]:
        values = [self.fully, self.partial, self.zero]
        return values if any(values) else [1]


def summarise_hits(result: Any) -> HitSummary:
    """把查询按覆盖程度分成三类。

    **为什么不能由 Recall 反推**：``Recall@k`` 是"标注片段覆盖率"的**宏平均**——
    某查询有 2 个标注只命中 1 个，它对 Recall 贡献 0.5，但它属于"部分覆盖"而不是
    "完全覆盖"。所以 ``Recall × 查询数`` 不等于任何真实计数。
    （早期版本就是这么算的，标签写"完全命中"更是错的；近期跑分碰巧对上，
    因为失败的查询恰好一条都没覆盖。）

    正确的量：
        - ``fully``  = 总数 − 未完全命中数（``failed_cases`` 即有漏覆盖标注的查询）
        - ``zero``   = 总数 − 至少命中一条的查询数（``HitRate`` 是真正的查询级比例，
                       所以 ``HitRate × 总数`` 是精确计数）
        - ``partial`` = 其余
    """
    total = result.metrics.total_queries
    fully = total - len(result.failed_cases())
    zero = total - round(result.metrics.hit_rate * total)
    partial = max(0, total - fully - zero)
    return HitSummary(fully=fully, partial=partial, zero=zero)


def _metric_values(result: Any) -> tuple[list[str], list[float], float]:
    """抽出用于画图的总体指标。"""
    metrics = result.metrics
    k = metrics.k
    by_k = getattr(result, "metrics_by_k", {}) or {}

    def recall_at(depth: int) -> float:
        item = by_k.get(depth)
        return float(item.recall_at_k) if item is not None else 0.0

    names = ["Recall@1", "Recall@3", f"Recall@{k}", "MRR", f"nDCG@{k}", f"HitRate@{k}"]
    values = [
        recall_at(1),
        recall_at(3),
        metrics.recall_at_k,
        metrics.mrr,
        metrics.ndcg_at_k,
        metrics.hit_rate,
    ]
    chance = float((result.config.get("chance_recall") or {}).get(k, 0.0))
    return names, values, chance


def save_overall_chart(result: Any, path: str | Path, *, title: str | None = None) -> Path:
    """画单次评测的总览图（指标条形图 + 命中环形图），返回文件路径。"""
    plt = _import_pyplot()
    labels = configure_fonts()

    names, values, chance = _metric_values(result)
    metrics = result.metrics
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    figure, (left, right) = plt.subplots(
        1, 2, figsize=(13.0, 5.4), dpi=140, gridspec_kw={"width_ratios": [2.2, 1.0]}
    )

    # ---- 左：总体指标条形图 ----
    positions = range(len(names))
    bars = left.bar(positions, values, color=_BAR_COLOR, width=0.62)
    left.set_ylim(0, 1.08)
    left.set_ylabel(labels.get("指标值", "value"))
    left.set_xticks(list(positions))
    left.set_xticklabels(names, fontsize=9)
    left.grid(axis="y", linestyle=":", alpha=0.5)
    left.set_axisbelow(True)
    for bar, value in zip(bars, values, strict=True):
        left.text(
            bar.get_x() + bar.get_width() / 2,
            value + 0.02,
            f"{value:.4f}",
            ha="center",
            va="bottom",
            fontsize=9,
        )
    if chance > 0:
        left.axhline(
            chance,
            color=_CHANCE_COLOR,
            linestyle="--",
            linewidth=1.2,
            label=f"{labels.get('随机基线', 'random baseline')}@{metrics.k} = {chance:.4f}",
        )
        left.legend(loc="upper right", fontsize=9)

    # ---- 右：按标注覆盖程度的查询三分（精确计数）----
    summary = summarise_hits(result)
    right.pie(
        summary.sizes(),
        labels=[
            labels.get("完全覆盖", "fully covered"),
            labels.get("部分覆盖", "partially covered"),
            labels.get("完全未命中", "no hit"),
        ],
        colors=[_HIT_COLOR, _PARTIAL_COLOR, _MISS_COLOR],
        autopct=lambda pct: f"{pct:.0f}%",
        startangle=90,
        counterclock=False,
        wedgeprops={"width": 0.42, "edgecolor": "white"},
        textprops={"fontsize": 9},
    )
    right.set_title(
        labels.get(
            f"查询覆盖情况（共 {summary.total} 条）", f"query coverage (n={summary.total})"
        ),
        fontsize=10,
    )

    config = result.config
    default_title = labels.get("检索评测总览", "retrieval evaluation")
    subtitle = (
        f"{config.get('corpus_docs')} docs / {config.get('corpus_chunks')} chunks  ·  "
        f"{config.get('embedder')}  ·  {config.get('chunking')}  ·  "
        f"{config.get('vector_store')}  ·  k={metrics.k}  ·  {metrics.total_queries} queries"
    )
    figure.suptitle(f"{title or default_title}\n{subtitle}", fontsize=12)
    figure.tight_layout(rect=(0, 0, 1, 0.93))
    figure.savefig(target, bbox_inches="tight")
    plt.close(figure)
    return target


def save_comparison_chart(rows: Sequence[dict[str, Any]], path: str | Path, *, k: int) -> Path:
    """画多配置对照图（分组条形图），返回文件路径。"""
    plt = _import_pyplot()
    labels = configure_fonts()

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    metrics = [
        ("R@1", "recall1"),
        ("R@3", "recall3"),
        (f"R@{k}", "recall5"),
        ("MRR", "mrr"),
        (f"nDCG@{k}", "ndcg"),
        (f"Hit@{k}", "hit"),
    ]
    group_count = len(metrics)
    config_count = max(len(rows), 1)
    width = 0.8 / config_count
    positions = list(range(group_count))

    figure, axis = plt.subplots(figsize=(12.0, 5.2), dpi=140)
    palette = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2"]
    for index, row in enumerate(rows):
        offsets = [p - 0.4 + width * (index + 0.5) for p in positions]
        values = [float(row[key]) for _, key in metrics]
        bars = axis.bar(
            offsets,
            values,
            width=width,
            label=str(row.get("key", f"config{index}")),
            color=palette[index % len(palette)],
        )
        for bar, value in zip(bars, values, strict=True):
            axis.text(
                bar.get_x() + bar.get_width() / 2,
                value + 0.015,
                f"{value:.3f}",
                ha="center",
                va="bottom",
                fontsize=8,
            )

    chance = float(rows[0].get("chance5", 0.0)) if rows else 0.0
    if chance > 0:
        axis.axhline(
            chance,
            color=_CHANCE_COLOR,
            linestyle="--",
            linewidth=1.2,
            label=f"{labels.get('随机基线', 'random baseline')}@{k} = {chance:.4f}",
        )

    axis.set_ylim(0, 1.08)
    axis.set_xticks(positions)
    axis.set_xticklabels([name for name, _ in metrics], fontsize=10)
    axis.set_ylabel(labels.get("指标值", "value"))
    axis.grid(axis="y", linestyle=":", alpha=0.5)
    axis.set_axisbelow(True)
    axis.legend(fontsize=9, ncols=2)
    axis.set_title(labels.get("配置对照", "config comparison"), fontsize=12)
    figure.tight_layout()
    figure.savefig(target, bbox_inches="tight")
    plt.close(figure)
    return target

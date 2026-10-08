"""检索指标：Recall@k / MRR / nDCG@k / HitRate。

指标定义（必须写明，否则数字不可复现、也无法在面试中辩护）：

**相关性是二值的**：一条检索结果（chunk）只要覆盖该查询的任一标注 quote，即判为相关。

1. ``Recall@k`` —— **以 quote 为计数单位**（分母与分块策略无关）
   = top-k 结果覆盖到的标注 quote 数 / 该查询标注 quote 总数
   注意：一个 chunk 可能覆盖多个 quote，此时它贡献多次命中；多个 chunk 覆盖同一
   quote 只算一次（集合语义）。

2. ``MRR`` / ``nDCG@k`` / ``HitRate`` —— **以 chunk 为计数单位**（标准 IR 口径）
   - MRR：第一个相关 chunk 排名的倒数，无相关结果时为 0，再对全部查询取均值
   - nDCG@k：增益 rel ∈ {0,1}，DCG = Σ rel_i / log2(i+1)（i 从 1 起）
   - HitRate：top-k 至少命中一个相关 chunk 的查询占比

**两套计数单位并存是刻意的**：Recall 的分母若按 chunk 计，就会随分块策略漂移
（切得越碎相关 chunk 越多，同一个检索质量算出来的 Recall 越难看），无法用于
跨策略对比；而 MRR/nDCG 关心的是排序质量，必须按 chunk 计。

**IDCG 的取法**：理想排序按 ``相关条目数上界 = min(标注 quote 数, k)`` 构造。
真实相关 chunk 数未知且依赖分块策略，用标注 quote 数作为上界可以保证 nDCG
在跨分块策略对比时口径一致。
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkRelevance:
    """一条检索结果的判定结果：它覆盖了哪些标注 quote。"""

    chunk_id: str
    covered_quotes: frozenset[str]


@dataclass(frozen=True)
class QueryScore:
    """单个查询的得分。"""

    recall: float
    reciprocal_rank: float
    ndcg: float
    hit: bool


@dataclass(frozen=True)
class RetrievalMetrics:
    """一组查询的聚合指标。"""

    k: int
    total_queries: int
    recall_at_k: float
    mrr: float
    ndcg_at_k: float
    hit_rate: float


def _dcg(relevances: list[bool]) -> float:
    """折损累计增益（增益为二值）。"""
    return sum(1.0 / math.log2(i + 1) for i, rel in enumerate(relevances, start=1) if rel)


def ndcg_at_k(relevances: list[bool], relevant_total: int, k: int) -> float:
    """按二值增益计算 nDCG@k。``relevant_total`` 为相关条目数上界。"""
    ideal_count = min(relevant_total, k)
    if ideal_count <= 0:
        return 0.0
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_count + 1))
    return _dcg(relevances[:k]) / idcg


def score_query(retrieved: list[ChunkRelevance], relevant_quotes: set[str], k: int) -> QueryScore:
    """给单个查询打分。

    ``retrieved`` 必须按检索排名从高到低排列；只有前 k 条参与计算。
    """
    if not relevant_quotes:
        raise ValueError("relevant_quotes 不能为空：相关性真值缺失会让指标失真")

    top = retrieved[:k]

    covered: set[str] = set()
    for item in top:
        covered |= item.covered_quotes & relevant_quotes

    relevances = [bool(item.covered_quotes & relevant_quotes) for item in top]
    first_hit = next((rank for rank, rel in enumerate(relevances, start=1) if rel), None)

    return QueryScore(
        recall=len(covered) / len(relevant_quotes),
        reciprocal_rank=1.0 / first_hit if first_hit else 0.0,
        ndcg=ndcg_at_k(relevances, len(relevant_quotes), k),
        hit=bool(first_hit),
    )


def compute_retrieval_metrics(scores: list[QueryScore], k: int) -> RetrievalMetrics:
    """聚合单查询得分为整体指标（均为宏平均，每条查询等权）。"""
    total = len(scores)
    if total == 0:
        return RetrievalMetrics(
            k=k, total_queries=0, recall_at_k=0.0, mrr=0.0, ndcg_at_k=0.0, hit_rate=0.0
        )
    return RetrievalMetrics(
        k=k,
        total_queries=total,
        recall_at_k=sum(s.recall for s in scores) / total,
        mrr=sum(s.reciprocal_rank for s in scores) / total,
        ndcg_at_k=sum(s.ndcg for s in scores) / total,
        hit_rate=sum(1 for s in scores if s.hit) / total,
    )


def random_recall_baseline(k: int, corpus_chunks: int, relevant_chunks: int = 1) -> float:
    """随机检索的期望 Recall@k（估算值）。

    假设某条查询在索引中有 ``relevant_chunks`` 个相关 chunk，从 ``corpus_chunks`` 个
    chunk 中均匀随机抽取 k 个，期望覆盖率
    ``1 - Π_{i=0}^{k-1} (N - r - i) / (N - i)``；当 ``r = 1`` 时约等于 ``k / N``。

    **为什么需要这个数**：Recall@k 会被"语料太小"稀释——例如语料只有 8 块而 k=5，
    随机抽取就有 62.5% 的期望覆盖率，此时 Recall@5 再高也说明不了什么。
    把它作为参考线下沉到报告里，可以避免用虚高的指标自我说服。

    注意：这是**近似**，它假设每条查询的相关 chunk 数固定为 ``relevant_chunks``，
    真实相关 chunk 数依赖分块策略；它的用途是判断指标区分度，不是精确对标。
    """
    if corpus_chunks <= 0 or relevant_chunks <= 0:
        return 0.0
    if k >= corpus_chunks or corpus_chunks - relevant_chunks < k:
        return 1.0

    miss = 1.0
    for i in range(k):
        miss *= (corpus_chunks - relevant_chunks - i) / (corpus_chunks - i)
    return 1.0 - miss

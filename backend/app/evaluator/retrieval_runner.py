"""检索评测运行器：语料入库 → 逐查询检索 → quote 覆盖判定 → 指标聚合 → Markdown 报告。

设计要点：
    1. **不依赖真实模型**：只用到 Embedder + 向量库，可反复跑、成本为零、数字稳定，
       适合作为"改前 / 改后"的对照基准（端到端 Agent 评测需要真实模型与预算，另行处理）。
    2. **相关性判定与分块解耦**：检索结果命中与否取决于它是否**覆盖**标注 quote，
       而不是它的 chunk id 是否与标注一致（见 retrieval_cases 的说明）。
    3. **一次检索、多 k 口径**：同一批检索结果按 k=1/3/5 分别计分（避免重复检索），
       并给出每个 k 的**随机基线**，用于判断指标是否被过小的语料稀释。
    4. **保留逐查询明细**：报告里带每条查询的命中情况与未覆盖的标注，
       失败明细就是 badcase 台账的原始素材。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.evaluator.retrieval_cases import (
    CorpusDoc,
    RetrievalCase,
    normalize,
    validate_dataset,
)
from app.evaluator.retrieval_metrics import (
    ChunkRelevance,
    QueryScore,
    RetrievalMetrics,
    compute_retrieval_metrics,
    random_recall_baseline,
    score_query,
)
from app.rag.chunker import chunk_document
from app.rag.vector_store import Chunk, ScoredChunk

_PREVIEW_CHARS = 80

# 随机基线超过该值时，在报告中给出"指标区分度不足"的告警
_CHANCE_WARN_THRESHOLD = 0.3


class SupportsRetrieval(Protocol):
    """检索器契约（``app.rag.retriever.Retriever`` 满足，测试可用桩替代）。"""

    async def add_document(
        self, document_id: str, text: str, chunk_size: int = 500, overlap: int = 50
    ) -> int: ...

    async def add_chunks(self, chunks: Sequence[Chunk]) -> int: ...

    async def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]: ...


@dataclass(frozen=True)
class RetrievedChunkView:
    """一条检索结果的评测视图。"""

    chunk_id: str
    document_id: str
    score: float
    covered_quotes: list[str]
    is_relevant: bool
    preview: str


@dataclass(frozen=True)
class RetrievalCaseResult:
    """单条查询的评测结果。

    ``score`` 与 ``missed_quotes`` 对应**主 k**；``scores`` 保留全部 k 口径的得分。
    """

    case_id: str
    category: str
    query: str
    score: QueryScore
    scores: dict[int, QueryScore]
    retrieved: list[RetrievedChunkView]
    missed_quotes: list[str]


@dataclass(frozen=True)
class RetrievalEvalResult:
    """一次检索评测的完整结果。"""

    metrics: RetrievalMetrics
    metrics_by_k: dict[int, RetrievalMetrics]
    cases: list[RetrievalCaseResult]
    config: dict[str, Any] = field(default_factory=dict)

    def category_metrics(self) -> dict[str, RetrievalMetrics]:
        """按业务域（category）分组的指标（主 k），用于定位"哪类问题检索最差"。"""
        grouped: dict[str, list[QueryScore]] = {}
        for case in self.cases:
            grouped.setdefault(case.category, []).append(case.score)
        return {
            category: compute_retrieval_metrics(scores, self.metrics.k)
            for category, scores in sorted(grouped.items())
        }

    def failed_cases(self) -> list[RetrievalCaseResult]:
        """主 k 下没有完全命中标注的查询（badcase 候选）。"""
        return [c for c in self.cases if c.missed_quotes]


def default_sweep(k: int) -> list[int]:
    """默认的 k 扫描口径：1、3 与主 k。"""
    return sorted({1, 3, k})


async def index_corpus(
    retriever: SupportsRetrieval,
    docs: Sequence[CorpusDoc],
    chunk_size: int = 500,
    overlap: int = 50,
    chunking: str = "fixed",
    max_tokens: int = 400,
    prepend_breadcrumb: bool = True,
) -> int:
    """把语料灌入检索器，返回分块总数。

    ``docs`` 必传：语料一律来自真实文档（``corpus_loader.build_corpus``），
    不存在"内置合成语料"的默认路径。

    ``chunking``：
        - ``fixed``（默认）：定长字符切块（``Retriever.add_document``），作为基线
        - ``structure``：结构感知切块（``chunker.chunk_document``），带 section/page 元数据
    两条路径共用同一套检索与评测口径，因此可以直接对照效果。

    ``prepend_breadcrumb``：结构切块时是否把章节路径拼进待嵌入文本。实测这是
    影响检索效果的关键开关（同章节的 chunk 会共享同一段标题文本）。

    注意 ``overlap`` 在两种切块下含义一致（**重叠量**）：定长模式下是重叠字符数，
    结构模式下透传为 ``overlap_tokens``。
    """
    corpus = list(docs)

    if chunking == "structure":
        total = 0
        for doc in corpus:
            pages = list(doc.pages) if doc.pages else [doc.text]
            result = chunk_document(
                doc.id,
                doc.title,
                pages,
                max_tokens=max_tokens,
                overlap_tokens=overlap,
                prepend_breadcrumb=prepend_breadcrumb,
            )
            total += await retriever.add_chunks(
                [
                    Chunk(
                        id=chunk.chunk_id,
                        text=chunk.content,
                        document_id=doc.id,
                        metadata=chunk.to_metadata(),
                        embed_text=chunk.embed_text,
                    )
                    for chunk in result.chunks
                ]
            )
        return total

    total = 0
    for doc in corpus:
        total += await retriever.add_document(
            doc.id, doc.text, chunk_size=chunk_size, overlap=overlap
        )
    return total


def covered_quotes(text: str, quotes: Sequence[str]) -> list[str]:
    """返回该文本覆盖了哪些标注 quote（忽略空白差异）。"""
    normalized = normalize(text)
    return [quote for quote in quotes if normalize(quote) in normalized]


async def run_retrieval_case(
    retriever: SupportsRetrieval,
    case: RetrievalCase,
    ks: Sequence[int],
    primary_k: int,
) -> RetrievalCaseResult:
    """跑一条检索用例（一次检索，按多个 k 计分）。"""
    hits = await retriever.search(case.query, top_k=max(ks))

    views: list[RetrievedChunkView] = []
    relevance: list[ChunkRelevance] = []
    for hit in hits:
        hit_quotes = covered_quotes(hit.chunk.text, case.relevant_quotes)
        views.append(
            RetrievedChunkView(
                chunk_id=hit.chunk.id,
                document_id=hit.chunk.document_id,
                score=hit.score,
                covered_quotes=hit_quotes,
                is_relevant=bool(hit_quotes),
                preview=hit.chunk.text[:_PREVIEW_CHARS],
            )
        )
        relevance.append(
            ChunkRelevance(chunk_id=hit.chunk.id, covered_quotes=frozenset(hit_quotes))
        )

    relevant = set(case.relevant_quotes)
    scores = {k: score_query(relevance, relevant, k) for k in ks}

    covered: set[str] = set()
    for view in views[:primary_k]:
        covered.update(view.covered_quotes)

    return RetrievalCaseResult(
        case_id=case.id,
        category=case.category,
        query=case.query,
        score=scores[primary_k],
        scores=scores,
        retrieved=views,
        missed_quotes=[q for q in case.relevant_quotes if q not in covered],
    )


async def run_retrieval_eval(
    retriever: SupportsRetrieval,
    cases: Sequence[RetrievalCase],
    docs: Sequence[CorpusDoc],
    k: int = 5,
    sweep: Sequence[int] | None = None,
    chunk_size: int = 500,
    overlap: int = 50,
    embedder_name: str = "unknown",
    chunking: str = "fixed",
    max_tokens: int = 400,
    prepend_breadcrumb: bool = True,
    extra_config: dict[str, Any] | None = None,
) -> RetrievalEvalResult:
    """跑完整检索评测。

    数据集不自洽（标注在语料中找不到等）时直接抛错，避免产出一组没有意义的数字。
    ``extra_config`` 用于携带语料构成、标注来源等元信息，由报告渲染。
    """
    eval_cases = list(cases)
    corpus = list(docs)

    problems = validate_dataset(corpus, eval_cases)
    if problems:
        raise ValueError("检索评测数据集不自洽：" + "；".join(problems))

    ks = sorted({*(sweep if sweep is not None else default_sweep(k)), k})

    chunk_count = await index_corpus(
        retriever,
        corpus,
        chunk_size=chunk_size,
        overlap=overlap,
        chunking=chunking,
        max_tokens=max_tokens,
        prepend_breadcrumb=prepend_breadcrumb,
    )
    return await evaluate_indexed(
        retriever,
        eval_cases,
        corpus_docs=len(corpus),
        chunk_count=chunk_count,
        k=k,
        sweep=ks,
        chunking=chunking,
        chunk_size=chunk_size,
        overlap=overlap,
        max_tokens=max_tokens,
        prepend_breadcrumb=prepend_breadcrumb,
        embedder_name=embedder_name,
        extra_config=extra_config,
    )


async def evaluate_indexed(
    retriever: SupportsRetrieval,
    cases: Sequence[RetrievalCase],
    *,
    corpus_docs: int,
    chunk_count: int,
    k: int = 5,
    sweep: Sequence[int] | None = None,
    chunking: str = "fixed",
    chunk_size: int = 500,
    overlap: int = 50,
    max_tokens: int = 400,
    prepend_breadcrumb: bool = True,
    embedder_name: str = "unknown",
    extra_config: dict[str, Any] | None = None,
) -> RetrievalEvalResult:
    """**对已建好索引的检索器**做测量（不索引）。

    为什么要把"索引"与"测量"拆开：消融实验里四条臂必须共用**同一份 chunk 与同一份
    向量**，否则效果差异里会混入切块/编码差异。用 :func:`run_retrieval_eval` 每条臂
    都会重新索引一次（真实语料上光编码就要 7 分钟 × 4 条臂），既慢又可能引入不一致。

    ``chunk_count`` 由调用方给出（因为这里不索引，无法自己数）。
    """
    eval_cases = list(cases)
    ks = sorted({*(sweep if sweep is not None else default_sweep(k)), k})

    results = [await run_retrieval_case(retriever, case, ks, k) for case in eval_cases]

    metrics_by_k = {
        depth: compute_retrieval_metrics([r.scores[depth] for r in results], depth)
        for depth in ks
    }

    config: dict[str, Any] = {
        "k": k,
        "sweep": ks,
        "chunking": chunking,
        "chunk_size": chunk_size,
        "overlap": overlap,
        "max_tokens": max_tokens,
        "prepend_breadcrumb": prepend_breadcrumb,
        "embedder": embedder_name,
        "corpus_docs": corpus_docs,
        "corpus_chunks": chunk_count,
        "chance_recall": {depth: random_recall_baseline(depth, chunk_count) for depth in ks},
    }
    if extra_config:
        config.update(extra_config)

    return RetrievalEvalResult(
        metrics=metrics_by_k[k],
        metrics_by_k=metrics_by_k,
        cases=results,
        config=config,
    )


def _corpus_section(result: RetrievalEvalResult) -> list[str]:
    """渲染语料构成（含被排除文档与原因）——真实语料必须先交代"用了什么、排除了什么"。"""
    reports = result.config.get("corpus_reports") or []
    if not reports:
        return []
    rows = [
        "",
        "## 语料构成",
        "",
        "| 来源 | 页数 | 文字页 | 文字页占比 | 清洗后字符 | 页均 | 清洗移除 | 结论 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        verdict = "纳入" if r.get("included") else "排除"
        rows.append(
            f"| {r.get('source')} | {r.get('page_count')} | {r.get('text_pages')} | "
            f"{r.get('text_page_ratio', 0):.0%} | {r.get('chars')} | "
            f"{r.get('avg_chars_per_text_page', 0):.0f} | "
            f"{r.get('removed_char_ratio', 0):.1%} | {verdict} |"
        )
    excluded = [r for r in reports if not r.get("included")]
    if excluded:
        rows += ["", "被排除的文档及原因：", ""]
        rows += [f"- `{r.get('source')}`：{r.get('reason')}" for r in excluded]
    degraded = [r for r in reports if r.get("included") and r.get("degraded")]
    if degraded:
        rows += ["", "清洗降级的文档（噪声识别可能不可靠）：", ""]
        rows += [f"- `{r.get('source')}`：{r.get('degraded_reason')}" for r in degraded]
    return rows


def _provenance_section(result: RetrievalEvalResult) -> list[str]:
    """渲染标注来源——不声明标注来源与审核状态的评测分数是不可信的。"""
    provenance = result.config.get("evalset_provenance")
    if not provenance:
        return []
    generators = "、".join(
        f"{name}×{count}" for name, count in (provenance.get("by_generator") or {}).items()
    )
    rows = [
        "",
        "## 标注来源",
        "",
        f"- 生成方式：{generators or '未知'}",
        f"- 审核状态：已审核 {provenance.get('reviewed', 0)} 条 / "
        f"未审核 {provenance.get('unreviewed', 0)} 条",
        f"- 问题与原文的最大公共子串：{provenance.get('max_leak_chars', 0)} 字",
    ]
    if provenance.get("note"):
        rows.append(f"- 说明：{provenance['note']}")
    if provenance.get("unreviewed", 0) > 0:
        rows += [
            "",
            "> ⚠️ **标注可信度提示**：本报告的标注为**模型自动生成且未经人工审核**。"
            "自动提问通常比真人提问更贴近文档，因此这里的分数**偏乐观**，"
            "适合做版本间对比（改前/改后），不宜当作对外宣称的绝对效果。"
            "建议人工抽检若干条并把 ``reviewed`` 置为 true 后再引用具体数值。",
        ]
    return rows


def _sweep_table(result: RetrievalEvalResult) -> list[str]:
    """k 扫描表 + 区分度告警。"""
    cfg = result.config
    chance: dict[int, float] = cfg.get("chance_recall", {})
    rows = [
        "",
        "## k 扫描（同一批检索结果的不同 k 口径）",
        "",
        "| k | Recall@k | MRR | nDCG@k | HitRate@k | 随机基线 Recall@k |",
        "|---|---|---|---|---|---|",
    ]
    for depth, m in sorted(result.metrics_by_k.items()):
        rows.append(
            f"| {depth} | {m.recall_at_k:.4f} | {m.mrr:.4f} | {m.ndcg_at_k:.4f} | "
            f"{m.hit_rate:.4f} | {chance.get(depth, 0.0):.4f} |"
        )

    primary_chance = chance.get(result.metrics.k, 0.0)
    if primary_chance >= _CHANCE_WARN_THRESHOLD:
        rows += [
            "",
            f"> ⚠️ **区分度告警**：语料仅 {cfg.get('corpus_chunks')} 块，k={result.metrics.k} 的"
            f"随机基线已达 {primary_chance:.4f}，Recall@{result.metrics.k} 的动态范围被压缩，"
            "该口径下的结论区分度有限（MRR / nDCG 为排序指标，不受此影响）。"
            "建议扩充语料或改用更小的 k 作为主口径。",
        ]
    return rows


def format_retrieval_report(
    result: RetrievalEvalResult,
    generated_at: str,
    title: str = "检索评测报告",
) -> str:
    """渲染 Markdown 报告（配置、总览、k 扫描、分类指标、badcase、逐查询明细）。"""
    m = result.metrics
    cfg = result.config
    chance = cfg.get("chance_recall", {}).get(m.k, 0.0)
    lines: list[str] = [
        f"# {title}",
        "",
        f"> 生成时间：{generated_at}",
        "> 口径说明：Recall@k 以**标注 quote** 为计数单位（分母与分块策略无关）；",
        "> MRR / nDCG@k / HitRate 以 **chunk** 为计数单位（标准 IR 口径）。"
        "详见 `retrieval_metrics.py`。",
        "",
        "## 评测配置",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 主口径 k | {cfg.get('k')} |",
        f"| k 扫描 | {cfg.get('sweep')} |",
        f"| 切块策略 | {cfg.get('chunking', 'fixed')}（chunk_size/overlap = "
        f"{cfg.get('chunk_size')}/{cfg.get('overlap')}，max_tokens = {cfg.get('max_tokens')}） |",
        f"| Embedding | {cfg.get('embedder')} |",
        f"| 向量库 | {cfg.get('vector_store', 'memory')} |",
        f"| 语料 | {cfg.get('corpus_docs')} 篇 / {cfg.get('corpus_chunks')} 块 |",
        f"| 用例数 | {m.total_queries} |",
        "",
        "## 总览（主口径）",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| Recall@{m.k} | {m.recall_at_k:.4f} |",
        f"| MRR | {m.mrr:.4f} |",
        f"| nDCG@{m.k} | {m.ndcg_at_k:.4f} |",
        f"| HitRate@{m.k} | {m.hit_rate:.4f} |",
        f"| 随机基线 Recall@{m.k}（估算） | {chance:.4f} |",
    ]

    lines += _corpus_section(result)
    lines += _provenance_section(result)
    lines += _sweep_table(result)

    lines += [
        "",
        "## 分类指标（主口径）",
        "",
        f"| 业务域 | 查询数 | Recall@{m.k} | MRR | nDCG@{m.k} | HitRate@{m.k} |",
        "|---|---|---|---|---|---|",
    ]
    for category, cm in result.category_metrics().items():
        lines.append(
            f"| {category} | {cm.total_queries} | {cm.recall_at_k:.4f} | "
            f"{cm.mrr:.4f} | {cm.ndcg_at_k:.4f} | {cm.hit_rate:.4f} |"
        )

    failed = result.failed_cases()
    lines += [
        "",
        "## 未完全命中的查询（badcase 候选）",
        "",
    ]
    if not failed:
        lines.append("无：全部查询均覆盖了标注 quote。")
    else:
        lines += [
            f"共 {len(failed)} 条：",
            "",
            "| 用例 | 业务域 | 查询 | 未覆盖的标注 |",
            "|---|---|---|---|",
        ]
        for case in failed:
            missed = "<br>".join(f"`{q}`" for q in case.missed_quotes)
            lines.append(f"| {case.case_id} | {case.category} | {case.query} | {missed} |")

    lines += [
        "",
        "## 逐查询明细（主口径）",
        "",
        "| 用例 | 查询 | Recall | RR | nDCG | 命中 | top-1 chunk |",
        "|---|---|---|---|---|---|---|",
    ]
    for case in result.cases:
        top1 = case.retrieved[0] if case.retrieved else None
        top1_desc = f"`{top1.chunk_id}`" if top1 else "—"
        lines.append(
            f"| {case.case_id} | {case.query} | {case.score.recall:.2f} | "
            f"{case.score.reciprocal_rank:.2f} | {case.score.ndcg:.2f} | "
            f"{'✅' if case.score.hit else '❌'} | {top1_desc} |"
        )

    lines.append("")
    return "\n".join(lines)

"""检索评测集成测试。

分两层：
    - **桩检索器**：精确控制返回结果，断言评测口径（命中 / 未命中 / badcase 明细）正确；
    - **真实检索器**：跑通全量数据集，验证管线与报告生成（不追求分数，只保证不崩）。
"""

from __future__ import annotations

from app.evaluator.retrieval_cases import CorpusDoc, RetrievalCase, load_cases, load_corpus
from app.evaluator.retrieval_runner import (
    covered_quotes,
    default_sweep,
    format_retrieval_report,
    index_corpus,
    run_retrieval_eval,
)
from app.rag.embedder import Embedder
from app.rag.retriever import Retriever
from app.rag.vector_store import Chunk, InMemoryVectorStore, ScoredChunk

_DOC_DELIVERY = CorpusDoc(id="d1", title="交付", text="延期交付须提前预警，避免断线。")
_DOC_STOCK = CorpusDoc(id="d2", title="库存", text="成品 DOS 目标区间为 15 至 25 天。")
_DOCS = [_DOC_DELIVERY, _DOC_STOCK]

_CASES = [
    RetrievalCase(
        id="c1",
        category="交付",
        query="延期要预警吗",
        relevant_quotes=["延期交付须提前预警"],
    ),
    RetrievalCase(
        id="c2",
        category="库存",
        query="DOS 目标是多少",
        relevant_quotes=["成品 DOS 目标区间为 15 至 25 天"],
    ),
]


def _hit(chunk_id: str, doc_id: str, text: str, score: float = 1.0) -> ScoredChunk:
    return ScoredChunk(chunk=Chunk(id=chunk_id, text=text, document_id=doc_id), score=score)


class StubRetriever:
    """按查询返回预设结果的桩检索器（验证评测口径用）。"""

    def __init__(self, hits: dict[str, list[ScoredChunk]]) -> None:
        self._hits = hits

    async def add_document(
        self, document_id: str, text: str, chunk_size: int = 500, overlap: int = 50
    ) -> int:
        return 1

    async def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
        return self._hits.get(query, [])[:top_k]


class HashingEmbedder(Embedder):
    """字符频率哈希向量（确定性、无语义），仅测试用。"""

    dim = 128

    async def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for ch in text.lower():
            vec[ord(ch) % self.dim] += 1.0
        return vec


async def test_perfect_retriever_scores_one() -> None:
    stub = StubRetriever(
        {
            "延期要预警吗": [_hit("d1-0", "d1", _DOC_DELIVERY.text)],
            "DOS 目标是多少": [_hit("d2-0", "d2", _DOC_STOCK.text)],
        }
    )

    result = await run_retrieval_eval(stub, cases=_CASES, docs=_DOCS, k=5)

    assert result.metrics.recall_at_k == 1.0
    assert result.metrics.mrr == 1.0
    assert result.metrics.hit_rate == 1.0
    assert result.failed_cases() == []


async def test_bad_retriever_scores_zero_and_reports_badcase() -> None:
    """检索错文档 / 检索为空时，指标为 0 且 badcase 明细里能看到未覆盖的标注。"""
    stub = StubRetriever(
        {
            "延期要预警吗": [_hit("d2-0", "d2", _DOC_STOCK.text)],
            "DOS 目标是多少": [],
        }
    )

    result = await run_retrieval_eval(stub, cases=_CASES, docs=_DOCS, k=5)

    assert result.metrics.recall_at_k == 0.0
    assert result.metrics.hit_rate == 0.0
    assert len(result.failed_cases()) == 2
    assert result.failed_cases()[0].missed_quotes == ["延期交付须提前预警"]


async def test_category_metrics_group_by_domain() -> None:
    stub = StubRetriever(
        {
            "延期要预警吗": [_hit("d1-0", "d1", _DOC_DELIVERY.text)],
            "DOS 目标是多少": [],
        }
    )

    result = await run_retrieval_eval(stub, cases=_CASES, docs=_DOCS, k=5)
    by_category = result.category_metrics()

    assert set(by_category) == {"交付", "库存"}
    assert by_category["交付"].recall_at_k == 1.0
    assert by_category["库存"].recall_at_k == 0.0


def test_covered_quotes_ignores_whitespace_differences() -> None:
    quotes = ["成品DOS目标区间为15至25天"]

    assert covered_quotes("成品 DOS 目标区间为\n15 至 25 天", quotes) == quotes
    assert covered_quotes("完全无关的文本", quotes) == []


async def test_index_corpus_returns_chunk_count() -> None:
    assert await index_corpus(StubRetriever({}), _DOCS) == 2


async def test_report_contains_expected_sections() -> None:
    stub = StubRetriever(
        {
            "延期要预警吗": [_hit("d1-0", "d1", _DOC_DELIVERY.text)],
            "DOS 目标是多少": [],
        }
    )
    result = await run_retrieval_eval(stub, cases=_CASES, docs=_DOCS, k=5)

    report = format_retrieval_report(result, generated_at="2026-01-01 00:00 UTC")

    assert "# 检索评测报告" in report
    assert "2026-01-01 00:00 UTC" in report
    assert "Recall@5" in report
    assert "## 分类指标" in report
    assert "badcase 候选" in report
    assert "c2" in report  # 失败用例出现在明细里


async def test_real_retriever_smoke_full_dataset() -> None:
    """真实检索器 + 占位 embedding 跑全量数据集：管线可跑通、报告可生成。"""
    retriever = Retriever(InMemoryVectorStore(), HashingEmbedder())

    result = await run_retrieval_eval(retriever, k=5, embedder_name="hashing-test")

    assert result.metrics.total_queries == len(load_cases())
    assert 0.0 <= result.metrics.recall_at_k <= 1.0
    assert 0.0 <= result.metrics.mrr <= 1.0
    assert 0.0 <= result.metrics.ndcg_at_k <= 1.0
    assert result.config["corpus_docs"] == len(load_corpus())
    assert result.config["corpus_chunks"] > 0
    assert "hashing-test" in format_retrieval_report(result, generated_at="t")


async def test_eval_produces_multi_k_sweep() -> None:
    """一次检索、多 k 口径：k 越大 Recall 不应下降（单调性）。"""
    stub = StubRetriever(
        {
            "延期要预警吗": [
                _hit("d1-1", "d1", "无关内容一"),
                _hit("d1-0", "d1", _DOC_DELIVERY.text),
            ],
            "DOS 目标是多少": [_hit("d2-0", "d2", _DOC_STOCK.text)],
        }
    )

    result = await run_retrieval_eval(stub, cases=_CASES, docs=_DOCS, k=5, sweep=[1, 3, 5])

    assert sorted(result.metrics_by_k) == [1, 3, 5]
    assert result.metrics.k == 5
    assert result.metrics_by_k[1].recall_at_k <= result.metrics_by_k[5].recall_at_k
    # 主口径的 score 必须与 metrics_by_k[5] 口径一致
    assert result.metrics is result.metrics_by_k[5]


async def test_report_warns_when_corpus_too_small_for_discrimination() -> None:
    """语料过小导致随机基线过高时，报告必须显式告警，避免用虚高指标自我说服。"""
    stub = StubRetriever({"延期要预警吗": [_hit("d1-0", "d1", _DOC_DELIVERY.text)]})

    result = await run_retrieval_eval(stub, cases=_CASES[:1], docs=_DOCS, k=5)
    report = format_retrieval_report(result, generated_at="t")

    assert result.config["chance_recall"][5] == 1.0  # 2 块语料取 5 条 → 必然全覆盖
    assert "区分度告警" in report
    assert "## k 扫描" in report
    assert "随机基线 Recall@k" in report


def test_default_sweep_includes_primary_k() -> None:
    assert default_sweep(5) == [1, 3, 5]
    assert 10 in default_sweep(10)

"""稀疏检索（BM25）测试。

重点测三件事：
    1. **中文切分**：不依赖分词器，靠字符二元组；数字/型号要能整串命中；
    2. **BM25 行为**：词频、文档长度归一化、罕见词权重更高；
    3. **幂等覆盖**：同 id 重复写入按更新处理，与向量库语义一致（否则两路索引会不一致）。
"""

from __future__ import annotations

from app.rag.sparse import BM25Index, tokenize
from app.rag.vector_store import Chunk


def _chunk(chunk_id: str, text: str) -> Chunk:
    return Chunk(id=chunk_id, text=text, document_id="d1")


def test_tokenize_cjk_uses_bigrams() -> None:
    assert tokenize("换电站") == ["换电", "电站"]


def test_tokenize_single_cjk_char_survives() -> None:
    """单字串不能因为凑不出二元组而丢失信号。"""
    assert "电" in tokenize("电")


def test_tokenize_keeps_ascii_tokens_and_digits() -> None:
    tokens = tokenize("IATF16949 与 V2G 标准")

    assert "iatf16949" in tokens
    assert "v2g" in tokens


def test_tokenize_is_case_insensitive() -> None:
    assert tokenize("V2G") == tokenize("v2g")


def test_search_finds_exact_phrase_match() -> None:
    index = BM25Index()
    index.add_chunks(
        [
            _chunk("c1", "供应商须提交营业执照与 IATF16949 体系证书。"),
            _chunk("c2", "员工培训每季度开展一次，覆盖安全生产内容。"),
            _chunk("c3", "电池包在极限工况下不会从车身脱离。"),
        ]
    )

    hits = index.search("IATF16949", top_k=2)

    assert hits
    assert hits[0].chunk.id == "c1"


def test_search_ranks_rare_term_above_common_term() -> None:
    """罕见词（IDF 高）应压过在所有文档都出现的常见词。"""
    index = BM25Index()
    index.add_chunks(
        [
            _chunk("c1", "质量管理体系要求。特殊条款号 8.5.1。"),
            _chunk("c2", "质量管理体系要求。"),
            _chunk("c3", "质量管理体系要求。"),
        ]
    )

    hits = index.search("质量管理体系 8.5.1", top_k=3)

    assert hits[0].chunk.id == "c1"


def test_search_returns_empty_for_unknown_query() -> None:
    index = BM25Index()
    index.add_chunks([_chunk("c1", "换电站布局规划")])

    assert index.search("量子计算", top_k=3) == []


def test_search_returns_empty_when_index_is_empty() -> None:
    assert BM25Index().search("任意查询", top_k=3) == []


def test_search_respects_top_k() -> None:
    index = BM25Index()
    index.add_chunks([_chunk(f"c{i}", "循环包装料箱管理规范") for i in range(5)])

    assert len(index.search("循环包装", top_k=2)) == 2


def test_add_chunks_is_idempotent_by_id() -> None:
    """同 id 重复写入必须覆盖而不是追加（与向量库 upsert 语义一致）。"""
    index = BM25Index()
    index.add_chunks([_chunk("c1", "旧内容：换电站")])
    index.add_chunks([_chunk("c1", "新内容：超充桩")])

    assert len(index) == 1
    assert index.search("超充桩", top_k=1)
    assert index.search("换电站", top_k=1) == []


def test_embed_text_takes_precedence_over_text() -> None:
    """结构切块的 embed_text（带章节面包屑）才是被检索的文本，两路索引必须一致。"""
    index = BM25Index()
    index.add_chunks(
        [
            Chunk(
                id="c1",
                text="提升复杂车位条件下的泊入泊出便利性。",
                document_id="d1",
                embed_text="智能驾驶 > 泊车体验\n提升复杂车位条件下的泊入泊出便利性。",
            )
        ]
    )

    assert index.search("泊车体验", top_k=1)


def test_average_length_tracks_documents() -> None:
    index = BM25Index()
    assert index.average_length == 0.0

    index.add_chunks([_chunk("c1", "换电站"), _chunk("c2", "换电站布局规划说明")])

    assert index.average_length > 0

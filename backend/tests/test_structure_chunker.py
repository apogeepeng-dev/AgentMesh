"""结构解析与结构感知切块测试。

用**构造文本**测逻辑（确定性、不依赖真实 PDF）；真实文档的效果验证放在
``scripts/`` 的探查脚本里，不进单测——否则文档一改测试就红。

造数遵循两个真实文档的实测特征：
    - LIMS 型：传统点线目录（"标题 ........ 12"）
    - NIO 型：目录页标题与页码分成两块，且一级章节写作 "4用户与社区"（编号后无空格），
      每页底部有一条长页脚导航
"""

from __future__ import annotations

import pytest

from app.evaluator.evalset import EvalItem, filter_page_queries
from app.evaluator.evalset_gen import is_page_query
from app.rag.chunker import (
    Paragraph,
    _pack,
    _tail_by_tokens,
    chunk_document,
    estimate_tokens,
    rebuild_paragraphs,
)
from app.rag.structure import Line as StructLine
from app.rag.structure import (
    detect_headings,
    detect_script,
    extract_toc_titles,
    is_heading_like,
    parse_numbering,
    to_lines,
)

# ---------------------------------------------------------------- 造数

_TOC_DOTTED = """目录
1. 供应商申请 ...................................................... 2
1.1 账号申请 ...................................................... 2
1.2 实验室地址创建 ................................................ 4
2. 文件审核 ........................................................ 6
2.1 文审要求 ...................................................... 6
"""

_TOC_BLOCKED = """目录
关于本报告
执行摘要
4用户与社区
5环境与自然
02
03
04
"""

_FOOTER = "目录 可持续发展管理 品质与共创 包容与共荣 合规与治理 附录用户与社区 环境与自然 05"


def _lims_pages() -> list[str]:
    body_1 = (
        "供应商须在提交申请时上传营业执照、IATF 16949 体系证书与 PPAP 文件包，"
        "由采购部门完成资质初筛后流转至质量部门复核，复核不通过的须写明驳回理由。"
    )
    body_2 = (
        "文审环节由采购、质量、工艺三方分别确认资料完整性，任一方驳回即退回供应商，"
        "供应商须在十个工作日内补充材料，逾期未补充的申请自动关闭。"
    )
    return [
        _TOC_DOTTED,
        f"1. 供应商申请\n1.1 账号申请\n{body_1}",
        f"1.2 实验室地址创建\n{body_2}",
        f"2. 文件审核\n2.1 文审要求\n{body_1}",
        f"2.1 文审要求\n{body_2}\n{_FOOTER}",
    ]


def _nio_pages() -> list[str]:
    para_a = (
        "蔚来将可持续发展理念融入企业长期战略，通过完善 ESG 治理架构、强化董事会监督机制、"
        "深化利益相关方沟通并开展双重重要性议题分析，系统识别与管理关键可持续发展议题。"
    )
    para_b = (
        "蔚来以技术创新与循环理念驱动企业发展，通过推进智能电动汽车核心技术突破、"
        "产品绿色设计与循环商业模式创新，提升资源利用效率并推动行业向低碳循环转型。"
    )
    return [
        _TOC_BLOCKED,
        f"关于本报告\n{para_a}\n{_FOOTER}",
        f"执行摘要\n推动低碳发展与生态保护\n{para_b}\n{_FOOTER}",
        f"4用户与社区\n可持续出行与服务\n{para_a}\n{_FOOTER}",
    ]


# ---------------------------------------------------------------- 目录与标题


def test_extract_toc_titles_from_dotted_toc() -> None:
    titles = extract_toc_titles(_lims_pages())

    assert "1.1 账号申请" in titles
    assert "2. 文件审核" in titles
    assert all("." * 4 not in t for t in titles)  # 点线已被剥掉
    assert all(not t.isdigit() for t in titles)  # 页码行不入词典


def test_extract_toc_titles_from_blocked_toc() -> None:
    """标题与页码分块的目录（NIO 型）：页码行要排除，标题要留下。"""
    titles = extract_toc_titles(_nio_pages())

    assert "关于本报告" in titles
    assert "4用户与社区" in titles
    assert "02" not in titles and "04" not in titles


def test_heading_like_rejects_footer_and_sentences() -> None:
    assert is_heading_like("执行摘要")
    assert not is_heading_like("供应商须在提交申请时上传营业执照。")
    assert not is_heading_like(_FOOTER)
    assert not is_heading_like("2025")
    assert not is_heading_like("8.8 台 / 次，同比提升 115%")


def test_parse_numbering_levels() -> None:
    assert parse_numbering("3.2 延迟交付") == ("3.2", 2, "延迟交付")
    assert parse_numbering("1.1.2 密码忘记如何处理") == ("1.1.2", 3, "密码忘记如何处理")
    assert parse_numbering("第一章 总则") == ("第一章", 1, "总则")
    assert parse_numbering("（一）总体要求")[1] == 1


def test_parse_numbering_rejects_years_and_data_rows() -> None:
    """回归：未收紧时实测有 224 处误报，年份与数据行必须排除。"""
    assert parse_numbering("2025 年环境、社会及公司治理报告") is None
    assert parse_numbering("8.8 台 / 次，同比提升 115%。") is None
    assert parse_numbering("2020  -  -") is None
    assert parse_numbering("2025 年，蔚来公司迈入第三发展阶段") is None


def test_parse_numbering_accepts_number_without_space() -> None:
    """NIO 一级章节写作 "4用户与社区"（编号后没有空格）。"""
    number, level, title = parse_numbering("4用户与社区")

    assert (number, level) == ("4", 1)
    assert title == "用户与社区"


def test_detect_headings_uses_toc_strategy() -> None:
    result = detect_headings(_lims_pages())

    assert result.strategy == "toc"
    assert result.confidence >= 0.9
    assert result.usable is True
    assert any(h.text == "1.1 账号申请" and h.source == "toc" for h in result.headings)
    # 行尾页码与页脚不应成为标题
    assert all(not h.text.isdigit() for h in result.headings)


def test_detect_headings_builds_section_path() -> None:
    result = detect_headings(_lims_pages())
    by_section = {s.section: s for s in result.sections}

    assert "1.1 账号申请" in by_section
    path = by_section["1.1 账号申请"].section_path
    assert path[0].startswith("1.") and path[-1] == "1.1 账号申请"
    assert by_section["1.1 账号申请"].parent_section.startswith("1.")


def test_detect_headings_on_blocked_toc_document() -> None:
    result = detect_headings(_nio_pages())

    texts = {h.text for h in result.headings}
    assert "关于本报告" in texts
    assert "4用户与社区" in texts
    assert result.strategy == "toc"


def test_long_chinese_body_line_is_not_dropped() -> None:
    """回归：曾把"长行 + 空格少"当页脚，结果吃掉了中文正文整段（中文不用空格）。

    页脚过滤是 cleaner 的职责；结构层不得再做一遍。
    """
    result = detect_headings(_lims_pages())
    by_section = {s.section: s for s in result.sections}

    body_lines = [ln.text for ln in by_section["1.1 账号申请"].lines]
    assert body_lines, "正文行被当成页脚丢掉了"
    assert body_lines[0].startswith("供应商须在提交申请时上传营业执照")


def test_layout_heading_requires_page_first_line() -> None:
    """回归：版式信号曾把页面中部的人名/图表标题误判为标题。

    NIO 报告的正文标题全是页面第一行，而误报（沈峰 曲玉 / 图 1 / 页脚残留）都在中段。
    """
    long_body = "这是一段足够长的正文内容，用来满足长度约束，让版式信号有机会被触发。" * 2
    pages = [
        "关于本报告\n" + long_body,  # 首行 → 应识别为标题
        long_body + "\n沈峰 曲玉\n" + long_body,  # 中段短行 → 不应识别
    ]

    result = detect_headings(pages)

    texts = {h.text for h in result.headings}
    assert "关于本报告" in texts
    assert "沈峰 曲玉" not in texts


def test_long_unpunctuated_block_is_hard_split() -> None:
    """回归：无标点长块曾产出 1002 token 的 chunk（上限 400）。"""
    blob = "供应商交付管理要求" * 200  # 无任何句末标点
    pages = [f"1. 供应商交付管理\n1.1 交付要求\n{blob}"]

    result = chunk_document("d1", "手册", pages, max_tokens=300)

    assert result.chunks
    assert max(c.token_count for c in result.chunks) <= 300


def test_numbering_namespace_prevents_wrong_parent() -> None:
    """回归：NIO 报告出现 `循环经济 > 1.4 重要性议题分析` 这类父子错乱。

    子编号必须落在父编号的命名空间内，否则不能挂上去。
    """
    long_body = "这是一段足够长的正文内容，用来保证章节区间非空，便于观察层级关系。" * 2
    pages = [
        "目录\n循环经济\n1.4 重要性议题分析\n10",
        f"循环经济\n{long_body}",
        f"1.4 重要性议题分析\n{long_body}",
    ]

    result = detect_headings(pages)
    paths = [s.section_path for s in result.sections]

    assert ["循环经济", "1.4 重要性议题分析"] not in paths
    assert any(p == ["1.4 重要性议题分析"] for p in paths)


def test_numbered_child_nests_under_numbered_parent() -> None:
    long_body = "供应商须提交资料并完成复核，复核不通过要写明理由，便于追踪整改情况。" * 2
    pages = [
        "目录\n1. 供应商申请\n1.1 账号申请\n2",
        f"1. 供应商申请\n{long_body}",
        f"1.1 账号申请\n{long_body}",
    ]

    result = detect_headings(pages)
    paths = [s.section_path for s in result.sections]

    assert ["1. 供应商申请", "1.1 账号申请"] in paths


def test_cross_script_headings_do_not_nest() -> None:
    """中英对照文档：英文小节不得挂到中文章节下。"""
    chinese = "供应商应遵守所有适用的健康与安全法律法规，并提供必要的防护措施与培训。" * 2
    english = "Suppliers shall comply with all applicable health and safety laws and regulations."
    pages = [
        f"1. 强迫劳动\n{chinese}",
        f"6. Working Hours\n{english}\n{english}",
    ]

    result = detect_headings(pages)
    paths = [s.section_path for s in result.sections]

    assert any("6. Working Hours" in p for p in paths)
    for path in paths:
        if len(path) > 1:
            assert not (path[0].startswith("6.") and path[1].startswith("1."))


def test_detect_script_classification() -> None:
    assert detect_script("供应商交付管理") == "cjk"
    assert detect_script("Suppliers shall comply") == "latin"
    assert detect_script("IATF 16949 体系证书") == "cjk"
    assert detect_script("2025 - 2026") == "neutral"


def test_chunk_carries_lang_metadata() -> None:
    long_body = "供应商须提交资料并完成复核，复核不通过要写明理由，便于追踪整改情况。" * 2
    pages = [f"1. 供应商申请\n1.1 账号申请\n{long_body}"]

    result = chunk_document("d1", "手册", pages)

    assert result.chunks
    assert all(c.lang in {"cjk", "latin", "neutral"} for c in result.chunks)
    assert result.chunks[0].to_metadata()["lang"] == result.chunks[0].lang


def test_overlap_does_not_break_token_limit() -> None:
    """重叠不得突破尺寸上限：放不下时宁可放弃重叠。"""
    blob = "供应商交付管理要求" * 200
    pages = [f"1. 供应商交付管理\n1.1 交付要求\n{blob}"]

    result = chunk_document("d1", "手册", pages, max_tokens=300)

    assert result.chunks
    assert max(c.token_count for c in result.chunks) <= 300


def _distinct_body(count: int = 30) -> str:
    """生成**互不相同**的句子——用重复文本测重叠会恒真，测不出问题。"""
    return "".join(
        f"第{i}条：供应商须提交第{i}类资料并完成复核，复核不通过要写明理由并跟踪整改。"
        for i in range(1, count + 1)
    )


def _structured_pages(body_count: int = 20) -> list[str]:
    """有 ≥3 个标题的页面（低于 3 个会走 fallback 降级路径，测不到结构切块）。"""
    return [
        f"1. 供应商申请\n1.1 账号申请\n{_distinct_body(body_count)}",
        f"1.2 实验室地址创建\n{_distinct_body(6)}",
    ]


def test_tail_by_tokens_aligns_to_sentence_boundary() -> None:
    text = "第一条要求内容。第二条要求内容。第三条要求内容。"
    tail = _tail_by_tokens(text, 12)

    assert tail in text
    assert tail.startswith("第三条")  # 从句子边界开始，而不是切在半个句子里


def test_tail_by_tokens_returns_empty_for_zero_budget() -> None:
    assert _tail_by_tokens("任意内容。", 0) == ""


def test_pack_inserts_overlap_between_chunks() -> None:
    """直接验证打包层的重叠（真实语料上重叠使 chunk 数 623→664）。"""
    paragraphs = [
        Paragraph(f"第{index}条：供应商须提交第{index}类资料并完成复核。", "paragraph", 1, 1)
        for index in range(1, 13)
    ]

    packed = _pack(
        paragraphs,
        doc_id="d",
        doc_title="t",
        section_path=["1", "1.1"],
        section="1.1",
        parent_section="1",
        max_tokens=100,
        min_tokens=20,
        prepend_breadcrumb=False,
        start_index=0,
        section_source="structure",
        overlap_tokens=40,
    )

    assert len(packed) >= 2
    assert packed[1].content[:20] in packed[0].content


def test_overlap_increases_total_content() -> None:
    """开启重叠后，全部 chunk 的正文总长度必然增加（重叠内容是额外计入的）。"""
    pages = _structured_pages()

    with_overlap = chunk_document("d1", "手册", pages, max_tokens=200, overlap_tokens=60)
    without = chunk_document("d1", "手册", pages, max_tokens=200, overlap_tokens=0)

    assert sum(len(c.content) for c in with_overlap.chunks) > sum(
        len(c.content) for c in without.chunks
    )


def test_detect_headings_falls_back_on_structureless_text() -> None:
    """没有任何结构信号时必须如实降级，而不是硬凑标题。"""
    pages = ["这是一段普通正文。" * 30]

    result = detect_headings(pages)

    assert result.usable is False
    assert result.strategy == "fallback"


# ---------------------------------------------------------------- 段落重建


def test_rebuild_paragraphs_merges_hard_wrapped_lines() -> None:
    """中文 PDF 抽取是硬换行，必须按句末标点合并，否则 chunk 里全是断句。"""
    lines = [
        StructLine(page=1, text="供应商须在提交申请时上传营业执照、IATF 16949 体系证书，"),
        StructLine(page=1, text="由采购部门完成资质初筛后流转至质量部门复核。"),
        StructLine(page=2, text="复核不通过的须写明驳回理由。"),
    ]

    paragraphs = rebuild_paragraphs(lines)

    assert len(paragraphs) == 2
    assert paragraphs[0].text == (
        "供应商须在提交申请时上传营业执照、IATF 16949 体系证书，"
        "由采购部门完成资质初筛后流转至质量部门复核。"
    )
    assert paragraphs[0].page_start == 1 and paragraphs[0].page_end == 1
    assert paragraphs[1].page_start == 2


def test_rebuild_paragraphs_keeps_list_items_separate() -> None:
    lines = [
        StructLine(page=1, text="要求如下："),
        StructLine(page=1, text="• 供应商须具备 IATF 16949 证书"),
        StructLine(page=1, text="• 供应商须通过现场审核"),
    ]

    paragraphs = rebuild_paragraphs(lines)

    assert [p.kind for p in paragraphs] == ["paragraph", "list", "list"]


def test_estimate_tokens_counts_cjk_differently() -> None:
    assert estimate_tokens("供应商交付管理") == 7  # 7 个汉字 → 7 token
    assert estimate_tokens("supplier") == 2  # 8 个非中文字符 → ceil(8/4) = 2


# ---------------------------------------------------------------- 切块


def test_chunk_document_emits_required_metadata() -> None:
    result = chunk_document("NIO-001", "蔚来 2025 ESG 报告", _lims_pages())

    chunk = result.chunks[0]
    assert chunk.chunk_id.startswith("NIO-001-")
    assert chunk.doc_id == "NIO-001"
    assert chunk.doc_title == "蔚来 2025 ESG 报告"
    assert chunk.section and chunk.section_path
    assert chunk.page_start >= 1 and chunk.page_end >= chunk.page_start
    assert chunk.token_count > 0
    assert chunk.content_type in {"paragraph", "list", "mixed"}
    assert chunk.section_source == "structure"


def test_chunk_embed_text_carries_breadcrumb() -> None:
    result = chunk_document("d1", "手册", _lims_pages(), prepend_breadcrumb=True)
    chunk = next(c for c in result.chunks if c.section_path)

    assert chunk.embed_text.startswith(" > ".join(chunk.section_path))
    assert chunk.content not in ("", None)
    assert chunk.content not in chunk.embed_text[: len(chunk.section_path)]  # 面包屑在前


def test_chunk_does_not_cross_sections() -> None:
    """核心不变式：任何 chunk 只属于一个 section。"""
    result = chunk_document("d1", "手册", _lims_pages())

    for chunk in result.chunks:
        assert len(chunk.section_path) >= 1
        assert chunk.section in chunk.section_path


def test_chunk_respects_max_tokens() -> None:
    long_page = "供应商须在提交申请时上传营业执照与 PPAP 文件包，由采购部门完成初筛。" * 40
    pages = ["1. 供应商申请\n1.1 账号申请\n" + long_page]

    result = chunk_document("d1", "手册", pages, max_tokens=200)

    assert len(result.chunks) > 1
    assert max(c.token_count for c in result.chunks) <= 260  # 允许单段轻微超出


def test_chunk_document_falls_back_and_says_so() -> None:
    """结构不可靠时必须降级，并在元数据里如实标注 section_source=fallback。"""
    pages = ["这是一段没有任何章节结构的普通正文，用于验证降级路径。" * 20]

    result = chunk_document("d1", "无结构文档", pages)

    assert result.strategy == "fallback"
    assert result.notes and "降级" in result.notes[0]
    assert all(c.section_source == "fallback" for c in result.chunks)
    assert all(c.section_path == [] for c in result.chunks)


def test_chunk_metadata_is_serializable() -> None:
    result = chunk_document("d1", "手册", _lims_pages())
    metadata = result.chunks[0].to_metadata()

    assert metadata["chunk_id"] == result.chunks[0].chunk_id
    assert isinstance(metadata["section_path"], list)
    assert "content" not in metadata  # 元数据不含正文，避免重复存储


# ---------------------------------------------------------------- 页数类过滤


def test_is_page_query_matches_page_number_questions() -> None:
    assert is_page_query("现场审核实施在目录中对应的页码是多少？")
    assert is_page_query("文档中关于试验管理的要求出现在哪一页？")
    assert is_page_query("第4.1节在文档第几页？")
    assert not is_page_query("更换供应商需要谁批准？")
    assert not is_page_query("试验记录需要保存多久？")


def test_filter_page_queries_removes_and_counts() -> None:
    items = [
        EvalItem(id="1", category="c", query="更换供应商需要谁批准？", relevant_quotes=["a"]),
        EvalItem(id="2", category="c", query="这一节在目录中的页码是多少？", relevant_quotes=["b"]),
    ]

    kept, removed = filter_page_queries(items)

    assert removed == 1
    assert [i.id for i in kept] == ["1"]


def test_to_lines_keeps_page_numbers() -> None:
    lines = to_lines(["第一页正文", "第二页\n第二页第二行"])

    assert [(ln.page, ln.text) for ln in lines] == [
        (1, "第一页正文"),
        (2, "第二页"),
        (2, "第二页第二行"),
    ]


@pytest.mark.parametrize("text", ["", "   ", "12", "。"])
def test_heading_like_edge_cases(text: str) -> None:
    assert not is_heading_like(text)

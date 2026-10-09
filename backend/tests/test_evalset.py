"""评测集读写与自动生成测试。

全部使用**桩客户端**：不触网、结果确定。真实 LLM 生成只在
``scripts/build_evalset.py`` 里跑一次，不进单测。

造数注意：文档片段必须长于 ``split_passages`` 的 ``min_chars``（默认 80），
否则根本切不出片段，测试会因为"没有可出题的片段"而失败——那是数据问题，不是逻辑问题。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.evaluator.evalset import (
    EvalItem,
    dump_jsonl,
    load_jsonl,
    provenance_summary,
    to_retrieval_cases,
)
from app.evaluator.evalset_gen import (
    generate_with_llm,
    is_valid_category,
    leak_chars,
    longest_common_substring,
    select_documents,
    select_passages,
    split_passages,
)
from app.evaluator.retrieval_cases import CorpusDoc
from app.runtime.model.client import ModelClient

_PASSAGE_A = (
    "供应商须在提交申请时上传营业执照、IATF 16949 体系证书、PPAP 文件包与最近一次的"
    "过程审核报告。采购部门完成资质初筛后流转至质量部门复核，复核不通过的须在系统中"
    "写明具体驳回理由，并通知供应商在十个工作日内补充材料。"
)
_PASSAGE_B = (
    "试验完成后须上传试验报告并填写结论，不合格项须发起整改并跟踪至关闭。报告与"
    "原始记录由实验室归档保存，保存期限不少于十年。归档数据可供后续批次追溯与客户"
    "审核调用，任何修改须留痕并记录修改人与修改时间。"
)

_QUOTE_A = "采购部门完成资质初筛后流转至质量部门复核"
_QUOTE_B = "报告与原始记录由实验室归档保存，保存期限不少于十年"

_QUERY_A = "资质初筛由哪个部门负责？"
_QUERY_B = "试验记录需要保存多久？"


def _doc(doc_id: str = "doc-a", text: str = _PASSAGE_A) -> CorpusDoc:
    return CorpusDoc(id=doc_id, title=doc_id, text=text, source=f"{doc_id}.pdf", page_count=3)


class StubClient(ModelClient):
    """按调用顺序返回预置响应。"""

    def __init__(self, payloads: list[str]) -> None:
        self._payloads = list(payloads)
        self.requests: list[dict[str, Any]] = []

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.requests.append(request)
        payload = self._payloads.pop(0) if self._payloads else ""
        return {"choices": [{"message": {"content": payload}, "finish_reason": "stop"}]}


def _payload(query: str, quote: str) -> str:
    return json.dumps({"query": query, "answer_quote": quote}, ensure_ascii=False)


# ---------------------------------------------------------------- 数据结构


def test_jsonl_round_trip(tmp_path: Path) -> None:
    items = [
        EvalItem(
            id="doc-a-01",
            category="供应商管理",
            query=_QUERY_A,
            relevant_quotes=[_QUOTE_A],
            source_doc="a.pdf",
            generated_by="llm:deepseek-chat",
            leak_chars=3,
        )
    ]
    path = tmp_path / "set.jsonl"

    assert dump_jsonl(items, path) == 1
    loaded = load_jsonl(path)

    assert loaded == items
    assert loaded[0].reviewed is False


def test_jsonl_rejects_unknown_field(tmp_path: Path) -> None:
    path = tmp_path / "bad.jsonl"
    path.write_text(
        json.dumps({"id": "x", "category": "c", "query": "q", "oops": 1}), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="未知字段"):
        load_jsonl(path)


def test_jsonl_reports_line_number_on_bad_json(tmp_path: Path) -> None:
    valid = json.dumps(
        {"id": "ok", "category": "c", "query": "q", "relevant_quotes": ["x"]},
        ensure_ascii=False,
    )
    path = tmp_path / "bad.jsonl"
    path.write_text(valid + "\nnot-json\n", encoding="utf-8")

    with pytest.raises(ValueError, match="第 2 行"):
        load_jsonl(path)


def test_to_retrieval_cases_maps_fields() -> None:
    item = EvalItem(id="i1", category="c", query="q", relevant_quotes=["quote"])

    case = to_retrieval_cases([item])[0]

    assert (case.id, case.category, case.query) == ("i1", "c", "q")
    assert case.relevant_quotes == ["quote"]


def test_provenance_summary_counts_generators() -> None:
    items = [
        EvalItem(id="1", category="c", query="q1", relevant_quotes=["a"], generated_by="llm:m"),
        EvalItem(id="2", category="c", query="q2", relevant_quotes=["b"], generated_by="llm:m"),
        EvalItem(
            id="3",
            category="c",
            query="q3",
            relevant_quotes=["c"],
            generated_by="human",
            reviewed=True,
            leak_chars=5,
        ),
    ]

    summary = provenance_summary(items)

    assert summary["total"] == 3
    assert summary["by_generator"] == {"llm:m": 2, "human": 1}
    assert summary["reviewed"] == 1 and summary["unreviewed"] == 2
    assert summary["max_leak_chars"] == 5


# ---------------------------------------------------------------- 片段切分


def test_split_passages_merges_short_lines() -> None:
    text = "\n".join(["第一行很短。", "第二行也很短。", "第三行还是短。"] * 3)

    passages = split_passages(text, min_chars=40, max_chars=200)

    assert passages
    assert all(len(p) >= 40 for p in passages)
    assert all(len(p) <= 200 for p in passages)


def test_split_passages_splits_long_block() -> None:
    """长块要按句末标点切开——切分点必须是句号一类的句子边界。"""
    long_text = "这是一个用来测试切分的完整句子。" * 30

    passages = split_passages(long_text, min_chars=50, max_chars=120)

    assert len(passages) > 1
    assert all(len(p) <= 130 for p in passages)


def test_split_passages_drops_too_short_text() -> None:
    assert split_passages("太短了。", min_chars=80) == []


def test_select_passages_spreads_across_document() -> None:
    passages = [f"p{i}" for i in range(20)]

    selected = select_passages(passages, 5)

    assert len(selected) == 5
    assert selected[0] == "p0"
    assert len(set(selected)) == 5


def test_select_passages_returns_all_when_fewer() -> None:
    assert select_passages(["a", "b"], 5) == ["a", "b"]
    assert select_passages(["a"], 0) == []


# ---------------------------------------------------------------- 泄漏检测


def test_longest_common_substring() -> None:
    assert longest_common_substring("abcdef", "xxcdeyy") == "cde"
    assert longest_common_substring("abc", "") == ""


def test_leak_chars_ignores_whitespace() -> None:
    assert leak_chars("IATF 16949 体系证书", "IATF16949体系证书") == len("IATF16949体系证书")


def test_leak_chars_is_high_when_query_copies_answer() -> None:
    assert leak_chars(f"请问{_QUOTE_A}吗？", _PASSAGE_A) >= 8


# ---------------------------------------------------------------- LLM 生成


async def test_generate_accepts_valid_item() -> None:
    client = StubClient([_payload(_QUERY_A, _QUOTE_A)])

    items, stats = await generate_with_llm([_doc()], client, per_doc=1)  # type: ignore[arg-type]

    assert len(items) == 1
    assert items[0].generated_by == "llm:deepseek-chat"
    assert items[0].reviewed is False
    assert items[0].relevant_quotes == [_QUOTE_A]
    assert items[0].leak_chars < 8
    assert stats.accepted == 1
    assert stats.llm_calls == 1


async def test_generate_prompt_contains_leak_constraint() -> None:
    """出题提示里必须明确禁止照抄原文，否则泄漏过滤会大量丢弃、白跑模型。"""
    client = StubClient([_payload(_QUERY_A, _QUOTE_A)])

    await generate_with_llm([_doc()], client, per_doc=1)  # type: ignore[arg-type]

    prompt = client.requests[0]["messages"][1]["content"]
    assert "不得连续照抄" in prompt
    assert client.requests[0]["temperature"] == 0


async def test_generate_rejects_quote_not_in_passage() -> None:
    client = StubClient([_payload("供应商资质怎么审？", "这句话在原文里根本不存在")])

    items, stats = await generate_with_llm([_doc()], client, per_doc=1)  # type: ignore[arg-type]

    assert items == []
    assert stats.rejected_quote_not_found == 1


async def test_generate_rejects_leaky_query() -> None:
    """问题照抄原文时必须丢弃——否则测的是字符串匹配而不是语义检索。"""
    client = StubClient([_payload(f"请问{_QUOTE_A}吗？", _QUOTE_A)])

    items, stats = await generate_with_llm([_doc()], client, per_doc=1)  # type: ignore[arg-type]

    assert items == []
    assert stats.rejected_leak == 1


async def test_generate_rejects_bad_json() -> None:
    client = StubClient(["我觉得这个问题很好，但我不打算输出 JSON"])

    items, stats = await generate_with_llm([_doc()], client, per_doc=1)  # type: ignore[arg-type]

    assert items == []
    assert stats.rejected_bad_json == 1


async def test_generate_dedupes_identical_queries() -> None:
    """两篇文档给出同一个问题与引用时，只保留一条。"""
    docs = [_doc("doc-a", _PASSAGE_A), _doc("doc-b", _PASSAGE_A)]
    payload = _payload(_QUERY_A, _QUOTE_A)
    client = StubClient([payload, payload])

    items, stats = await generate_with_llm(docs, client, per_doc=1)  # type: ignore[arg-type]

    assert len(items) == 1
    assert stats.rejected_duplicate == 1


async def test_generate_accepts_json_wrapped_in_prose() -> None:
    """模型常见行为：JSON 外面包一层说明文字或代码块。"""
    payload = "输出如下：\n```json\n" + _payload(_QUERY_A, _QUOTE_A) + "\n```"
    client = StubClient([payload])

    items, _stats = await generate_with_llm([_doc()], client, per_doc=1)  # type: ignore[arg-type]

    assert len(items) == 1


async def test_generate_records_client_error_without_aborting() -> None:
    class BoomClient(ModelClient):
        async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
            raise RuntimeError("网络抖动")

    items, stats = await generate_with_llm([_doc()], BoomClient(), per_doc=1)  # type: ignore[arg-type]

    assert items == []
    assert stats.errors and "网络抖动" in stats.errors[0]


async def test_generate_uses_injected_category() -> None:
    client = StubClient([_payload(_QUERY_A, _QUOTE_A)])

    items, _stats = await generate_with_llm(
        [_doc()], client, per_doc=1, category_of=lambda _doc: "供应商管理"  # type: ignore[arg-type,arg-type]
    )

    assert items[0].category == "供应商管理"


async def test_generate_uses_llm_category() -> None:
    """单篇大文档跨多个主题时，分类必须来自内容而不是文件名规则。"""
    payload = json.dumps(
        {"query": _QUERY_A, "answer_quote": _QUOTE_A, "category": "环境管理"},
        ensure_ascii=False,
    )
    client = StubClient([payload])

    items, _stats = await generate_with_llm([_doc()], client, per_doc=1)  # type: ignore[arg-type]

    assert items[0].category == "环境管理"


async def test_generate_falls_back_when_category_is_vague() -> None:
    payload = json.dumps(
        {"query": _QUERY_A, "answer_quote": _QUOTE_A, "category": "其他"},
        ensure_ascii=False,
    )
    client = StubClient([payload])

    items, _stats = await generate_with_llm(
        [_doc()], client, per_doc=1, category_of=lambda _d: "供应商管理"  # type: ignore[arg-type,arg-type]
    )

    assert items[0].category == "供应商管理"


async def test_force_category_overrides_model() -> None:
    payload = json.dumps(
        {"query": _QUERY_A, "answer_quote": _QUOTE_A, "category": "环境管理"},
        ensure_ascii=False,
    )
    client = StubClient([payload])

    items, _stats = await generate_with_llm(
        [_doc()], client, per_doc=1, force_category="可持续发展"  # type: ignore[arg-type]
    )

    assert items[0].category == "可持续发展"


def test_is_valid_category_filters_vague_and_long() -> None:
    assert is_valid_category("环境管理")
    assert not is_valid_category("其他")
    assert not is_valid_category("   ")
    assert not is_valid_category("这是一个特别特别长的分类名称超过上限")


def test_select_documents_by_filename_substring() -> None:
    docs = [
        CorpusDoc(id="nio", title="nio", text="x" * 100, source="NIO-2025-ESG.pdf"),
        CorpusDoc(id="lims", title="lims", text="x" * 100, source="LIMS手册.pdf"),
    ]

    assert [d.id for d in select_documents(docs, ["NIO"])] == ["nio"]
    assert [d.id for d in select_documents(docs, ["nio"])] == ["nio"]  # 大小写不敏感
    assert [d.id for d in select_documents(docs, ["NIO", "LIMS"])] == ["nio", "lims"]
    assert [d.id for d in select_documents(docs, None)] == ["nio", "lims"]
    assert select_documents(docs, ["不存在"]) == []


async def test_generate_covers_multiple_documents() -> None:
    docs = [_doc("doc-a", _PASSAGE_A), _doc("doc-b", _PASSAGE_B)]
    client = StubClient([_payload(_QUERY_A, _QUOTE_A), _payload(_QUERY_B, _QUOTE_B)])

    items, stats = await generate_with_llm(docs, client, per_doc=1)  # type: ignore[arg-type]

    assert len(items) == 2
    assert stats.passages_considered == 2
    assert {i.source_doc for i in items} == {"doc-a.pdf", "doc-b.pdf"}

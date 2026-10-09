"""检索评测的数据结构（对应 ITERATIONS 主题 5）。

**本文件只放结构与校验，不含任何数据。** 语料与标注一律来自磁盘：
    - 语料：``data/raw/docs/`` 下的真实文档（``corpus_loader.build_corpus``）
    - 标注：``data/evalset/*.jsonl``（``build_evalset`` 生成，``evalset.load_jsonl`` 读取）

早期版本在这里内置过一份 16 篇的合成汽车供应链语料与 34 条手写查询，并让
``run_retrieval_eval()`` 在未传参时默认用它。这有个隐患：**评测可能在你不知情的情况下
跑在合成数据上**（``run_eval.py`` 的 ``--corpus`` 默认值就是 synthetic）。
现已删除内置数据集并把 ``docs`` / ``cases`` 改为必传参数——编译期就能挡住，
而不是等到看报告时才发现数字来路不明。

标注方式（关键设计决策）：
    标注的是**原文片段（quote）**，不是 chunk id。
    chunk id 依赖分块参数（chunk_size / overlap），一旦调整分块策略（例如从定长切块
    改为结构感知切块），按 chunk id 标注的数据集就会整体失效；按 quote 标注则与
    分块策略解耦——检索结果只要**覆盖**该 quote 即算命中。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class CorpusDoc:
    """一篇语料文档。

    ``source`` / ``page_count`` / ``pages`` 用于引用溯源：需要知道内容来自哪个文件、
    哪一页，而 ``text`` 拼接后已丢失页边界。
    """

    id: str
    title: str
    text: str
    source: str = ""
    page_count: int = 0
    pages: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RetrievalCase:
    """一条检索评测用例。

    ``relevant_quotes`` 是**唯一的相关性真值**：只要某条检索结果覆盖其中任一 quote，
    该结果即判为与本次查询相关。
    """

    id: str
    category: str
    query: str
    relevant_quotes: list[str] = field(default_factory=list)
    note: str = ""


_WHITESPACE = re.compile(r"\s+")


def normalize(text: str) -> str:
    """去掉全部空白字符。

    语料/标注可能因换行、缩进而产生空白差异，直接做子串匹配会误判。
    统一去掉空白后比对，可让"标注是否存在于语料"的校验和运行时的覆盖判定
    都保持稳定。
    """
    return _WHITESPACE.sub("", text)


def validate_dataset(
    corpus: Sequence[CorpusDoc],
    cases: Sequence[RetrievalCase],
) -> list[str]:
    """校验数据集自洽性，返回问题列表（空列表 = 通过）。

    两份数据都必须显式传入（没有内置默认值）：校验的必须是**待评测的那一份**，
    否则就是"假安全"。

    检查三类错误：
    1. 文档 / 用例 id 重复；
    2. 用例没有标注（相关性真值缺失，指标会失真）；
    3. 标注 quote 在语料中找不到（标注写错或语料被改动 → 该用例永远不可能命中）。
    """
    docs = list(corpus)
    eval_cases = list(cases)

    problems: list[str] = []

    corpus_text = normalize("".join(doc.text for doc in docs))
    seen_ids: set[str] = set()
    for doc in docs:
        if doc.id in seen_ids:
            problems.append(f"文档 id 重复：{doc.id}")
        seen_ids.add(doc.id)

    case_ids: set[str] = set()
    for case in eval_cases:
        if case.id in case_ids:
            problems.append(f"用例 id 重复：{case.id}")
        case_ids.add(case.id)
        if not case.relevant_quotes:
            problems.append(f"{case.id}：缺少标注 quote")
        for quote in case.relevant_quotes:
            if normalize(quote) not in corpus_text:
                problems.append(f"{case.id}：标注 quote 在语料中找不到 -> {quote!r}")

    return problems

"""评测标注生成（真实语料）。

**为什么用"从文档片段出题"而不是"从检索结果出题"**：
    若题目由被评测的检索器产生，评测就是循环论证——检索到哪块就拿哪块出题，
    Recall 必然虚高。这里只从**文档正文**采样片段让模型出题，标注（quote）
    取自原文，与检索过程无关。

**自动生成的三道校验**（缺一不可，否则标注不可信）：
    1. **原文可定位**：模型给的 ``answer_quote`` 必须能在该片段中原样找到，
       否则丢弃——标注引用不了原文，评测就无从判定。
    2. **泄漏过滤**：问题与片段的最长公共子串不得超过 ``max_leak_chars``。
       否则问题照抄了答案的措辞，测的就不是"语义检索"而是"字符串匹配"。
    3. **去重**：问题归一化后不得重复。

**已知局限（必须写进报告）**：LLM 自动生成的提问通常比真人提问更"贴着文档"，
因此自动标注集上的分数**偏乐观**。报告会声明标注来源与审核状态；
严谨做法是补一小批人工手写提问作为 holdout，见 docs/ITERATIONS.md 待办。
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from app.evaluator.evalset import EvalItem
from app.evaluator.retrieval_cases import CorpusDoc, normalize
from app.runtime.model.client import ModelClient

PASSAGE_MIN_CHARS = 80
PASSAGE_MAX_CHARS = 500
DEFAULT_MAX_LEAK_CHARS = 8

# "页数类"问题：问某内容在第几页 / 目录对应页码。
# 这类问题对**检索质量**评测价值低（答案是一个页码，不体现语义匹配能力），
# 实测自动生成时占比不低（26 条里有 3 条），按要求过滤掉。
_PAGE_QUERY = re.compile(r"页码|第几页|哪一页|页数|对应.{0,6}页|目录中|出现在第.{0,4}页")


def is_page_query(query: str) -> bool:
    """判断问题是否属于"页数查询"类。"""
    return bool(_PAGE_QUERY.search(query))


_SENTENCE_END = re.compile(r"(?<=[。！？；])")
_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)

_SYSTEM_PROMPT = (
    "你是企业知识库检索评测的出题人。你的任务是针对给定的文档片段提出一个"
    "中文问题，用于检验检索系统能否找回这段内容。"
)

_USER_TEMPLATE = """【文档片段】
{passage}

请针对上面片段出 1 个问题，要求：
1. 该问题的答案必须完整包含在上面片段内；
2. 必须换一种说法，**不得连续照抄片段中 {max_leak} 个以上的汉字**；
3. 不要出现"上文""该片段""本文档""这份材料"等指代性说法，问题要能独立成立；
4. 再给这个问题标注**主题分类**：2~6 个汉字，取自片段实际内容
   （例如"环境管理""员工权益""公司治理""产品安全""供应链管理"），
   不要用"其他""其它""综合""无"这类空泛词；
5. 只输出一个 JSON 对象，不要额外解释：
{{"query": "问题", "answer_quote": "从片段中原样摘录的一句关键原文", "category": "主题分类"}}"""

# 分类合法性：太长的、或空泛词，一律退回按文档归类
_MAX_CATEGORY_CHARS = 12
_VAGUE_CATEGORIES = {"其他", "其它", "综合", "无", "未分类", "未知", "其他类"}


@dataclass
class GenStats:
    """生成过程的统计（用于在报告里交代标注是怎么来的）。"""

    passages_considered: int = 0
    llm_calls: int = 0
    accepted: int = 0
    rejected_bad_json: int = 0
    rejected_quote_not_found: int = 0
    rejected_leak: int = 0
    rejected_duplicate: int = 0
    rejected_page_query: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, int]:
        return {
            "passages_considered": self.passages_considered,
            "llm_calls": self.llm_calls,
            "accepted": self.accepted,
            "rejected_bad_json": self.rejected_bad_json,
            "rejected_quote_not_found": self.rejected_quote_not_found,
            "rejected_leak": self.rejected_leak,
            "rejected_duplicate": self.rejected_duplicate,
            "rejected_page_query": self.rejected_page_query,
        }


def split_passages(
    text: str,
    *,
    min_chars: int = PASSAGE_MIN_CHARS,
    max_chars: int = PASSAGE_MAX_CHARS,
) -> list[str]:
    """把正文切成适合出题的片段（合并短段、拆分超长段）。"""
    units: list[str] = []
    for block in re.split(r"\n+", text):
        block = block.strip()
        if not block:
            continue
        units.extend(_split_long_block(block, max_chars))

    passages: list[str] = []
    buffer = ""
    for unit in units:
        if buffer and len(buffer) + len(unit) + 1 > max_chars and len(buffer) >= min_chars:
            passages.append(buffer)
            buffer = unit
            continue
        buffer = f"{buffer}\n{unit}" if buffer else unit
        if len(buffer) >= min_chars:
            passages.append(buffer)
            buffer = ""
    # 尾部残块：能并进上一段就并（且不得突破 max_chars），否则作为独立片段
    # （过短的独立片段会在最后的长度过滤里被丢弃——它太短，出不了好题）
    if buffer:
        if (
            passages
            and len(buffer) < min_chars
            and len(passages[-1]) + len(buffer) + 1 <= max_chars
        ):
            passages[-1] = f"{passages[-1]}\n{buffer}"
        else:
            passages.append(buffer)
    return [p for p in passages if len(p) >= min_chars]


def _hard_split(text: str, max_chars: int) -> list[str]:
    """对没有任何句末标点的超长文本做硬切分（保证 ``len(p) <= max_chars`` 的不变式）。"""
    return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]


def _split_long_block(block: str, max_chars: int) -> list[str]:
    """按句末标点把超长块切成不超过 max_chars 的片段。"""
    if len(block) <= max_chars:
        return [block]
    sentences = [s for s in _SENTENCE_END.split(block) if s.strip()]
    chunks: list[str] = []
    buffer = ""
    for sentence in sentences:
        if len(sentence) > max_chars:
            if buffer:
                chunks.append(buffer)
                buffer = ""
            chunks.extend(_hard_split(sentence, max_chars))
            continue
        if buffer and len(buffer) + len(sentence) > max_chars:
            chunks.append(buffer)
            buffer = sentence
            continue
        buffer += sentence
    if buffer:
        chunks.append(buffer)
    return chunks or _hard_split(block, max_chars)


def longest_common_substring(a: str, b: str) -> str:
    """最长公共子串（用于检测"问题照抄答案"）。"""
    if not a or not b:
        return ""
    previous = [0] * (len(b) + 1)
    best_len = 0
    best_end = 0
    for i in range(1, len(a) + 1):
        current = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                current[j] = previous[j - 1] + 1
                if current[j] > best_len:
                    best_len = current[j]
                    best_end = i
        previous = current
    return a[best_end - best_len : best_end]


def leak_chars(query: str, passage: str) -> int:
    """问题与片段的最长公共子串长度（忽略空白差异）。"""
    return len(longest_common_substring(normalize(query), normalize(passage)))


def _extract_json(content: str) -> dict[str, str] | None:
    match = _JSON_BLOCK.search(content or "")
    if match is None:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    query = str(data.get("query", "")).strip()
    quote = str(data.get("answer_quote", "")).strip()
    if not query or not quote:
        return None
    return {
        "query": query,
        "answer_quote": quote,
        "category": str(data.get("category", "")).strip(),
    }


def select_passages(passages: list[str], count: int) -> list[str]:
    """均匀采样片段，避免只取到文档开头（真实文档前几页常是目录）。"""
    if count <= 0 or not passages:
        return []
    if len(passages) <= count:
        return list(passages)
    step = len(passages) / count
    return [passages[int(i * step)] for i in range(count)]


def select_documents(docs: Sequence[CorpusDoc], includes: Sequence[str] | None) -> list[CorpusDoc]:
    """按文件名子串筛选要出题的文档（``includes`` 为空则返回全部）。

    用途：语料里混着多份文档时，只针对其中某一份（如单篇 175 页的 ESG 报告）出题。
    """
    if not includes:
        return list(docs)
    wanted = [token.strip().lower() for token in includes if token.strip()]
    if not wanted:
        return list(docs)
    return [doc for doc in docs if any(token in doc.source.lower() for token in wanted)]


def is_valid_category(category: str) -> bool:
    """判断模型给的主题分类是否可用（过滤空泛词与超长串）。"""
    text = category.strip()
    if not text or len(text) > _MAX_CATEGORY_CHARS:
        return False
    return text not in _VAGUE_CATEGORIES


async def generate_with_llm(
    docs: list[CorpusDoc],
    client: ModelClient,
    *,
    model_id: str = "deepseek-chat",
    per_doc: int = 8,
    max_leak_chars: int = DEFAULT_MAX_LEAK_CHARS,
    concurrency: int = 4,
    category_of: Callable[[CorpusDoc], str] | None = None,
    force_category: str | None = None,
) -> tuple[list[EvalItem], GenStats]:
    """用模型为每篇文档出题，返回 (标注列表, 统计)。

    ``client`` 注入是为了可测试：单测传桩客户端，不触网。
    ``force_category`` 非空时，所有条目标注统一用它（会覆盖模型给的主题分类）。
    """
    stats = GenStats()
    semaphore = asyncio.Semaphore(max(1, concurrency))
    seen_queries: set[str] = set()
    lock = asyncio.Lock()

    async def one(doc: CorpusDoc, index: int, passage: str) -> EvalItem | None:
        async with semaphore:
            request = {
                "model": model_id,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": _USER_TEMPLATE.format(
                            passage=passage, max_leak=max_leak_chars
                        ),
                    },
                ],
            }
            try:
                response = await client.chat(request)
                stats.llm_calls += 1
            except Exception as exc:  # noqa: BLE001 - 单条失败不影响整批
                stats.errors.append(f"{doc.id}#{index}: {exc}")
                return None

        choice = (response.get("choices") or [{}])[0]
        content = (choice.get("message") or {}).get("content") or ""
        parsed = _extract_json(content)
        if parsed is None:
            stats.rejected_bad_json += 1
            return None

        quote = parsed["answer_quote"]
        if normalize(quote) not in normalize(passage):
            stats.rejected_quote_not_found += 1
            return None

        query = parsed["query"]
        if is_page_query(query):
            stats.rejected_page_query += 1
            return None
        leak = leak_chars(query, passage)
        if leak >= max_leak_chars:
            stats.rejected_leak += 1
            return None

        key = normalize(query)
        async with lock:
            if key in seen_queries:
                stats.rejected_duplicate += 1
                return None
            seen_queries.add(key)
            stats.accepted += 1

        category = force_category or ""
        if not category and is_valid_category(parsed["category"]):
            category = parsed["category"]
        if not category and callable(category_of):
            category = category_of(doc)
        if not category:
            category = doc.title
        return EvalItem(
            id=f"{doc.id}-{index:02d}",
            category=category,
            query=query,
            relevant_quotes=[quote],
            source_doc=doc.source or doc.id,
            generated_by=f"llm:{model_id}",
            leak_chars=leak,
            reviewed=False,
            note="自动生成，未经人工审核",
        )

    selected: list[tuple[CorpusDoc, int, str]] = []
    for doc in docs:
        passages = select_passages(split_passages(doc.text), per_doc)
        stats.passages_considered += len(passages)
        selected.extend((doc, i, p) for i, p in enumerate(passages, start=1))

    results = await asyncio.gather(*(one(d, i, p) for d, i, p in selected))
    items = [r for r in results if r is not None]
    return items, stats
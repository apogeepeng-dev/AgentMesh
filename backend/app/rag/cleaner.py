"""文档清洗（RAG cleaner）。

**要解决的问题**：真实企业 PDF 的正文里混着页眉、页脚、页码与水印。
实测某操作手册的水印行出现在 11/15 页（73%）——不剥离的话，这段文字会在
每个 chunk 中重复出现，成为高频噪声，既污染 embedding 又挤占上下文。

**设计一：按"跨页频率"动态识别噪声行，而不是维护固定黑名单。**
    - 理由：文档集会变，黑名单必然失效；而"同一行在多数页面重复出现"是
      页眉/页脚/水印的通用特征。
    - 代价：若某篇文档每页都重复一段**真·正文**，会被误删。由下面的"移除预算"兜底。

**设计二：分级清洗 + 非对称移除预算（血泪教训）。**
    最初版本把数字统一归一化（``12`` → ``#``）后再统计频率，于是
    "第 1 节 供应商流程" 与 "第 2 节 供应商流程" 变成同一个模式，
    在一份高度模板化的文档上**把全文删成了空字符串**，而且是静默发生的。
    现在改成两级，并给出**不同松紧的预算**：
        第 1 级（安全）：**完全相同的重复行** → 移除。一行在 ≥40% 的页面上
            逐字相同，几乎不可能是正文，因此预算放宽到 ``safe_budget``（默认 80%）。
        第 2 级（激进）：数字归一化后再判噪声 → 用于抓"页码会变"的页脚
            （如 "第 3 页 / 共 6 页"）。这一级会合并"仅数字不同"的行，
            因此预算收紧到 ``aggressive_budget``（默认 30%）。
    预算的作用是**回退闸门**，不是精度调节：第 2 级超预算就退回第 1 级的结果；
    第 1 级超预算才彻底放弃清洗。宁可不洗，也不能把语料洗没。
    （曾经给两级套用同一个 30% 预算，结果正文较短、页脚占比偏高的文档
    直接放弃清洗——安全层不需要那么紧的闸门。）

已知未覆盖：罗马数字页码（``i``/``ii``）不处理——``civil`` 这类正常英文词
会与罗马数字字符集完全重合，误删风险高于收益。
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

_DIGITS = re.compile(r"\d+")

# 纯页码行的形态（实测样本："12"、"10"、"- 1 -"、"第 3 页"、"Page 5"）
_PAGE_NUMBER_PATTERNS = (
    re.compile(r"^[-—–\s]*\d{1,4}[-—–\s]*$"),
    re.compile(r"^第\s*\d{1,4}\s*页$"),
    re.compile(r"^(?:page|p\.)\s*\d{1,4}$", re.IGNORECASE),
)

_BLANK_LINES = re.compile(r"\n{3,}")

# 回退闸门：安全层（仅删完全相同的行）放宽，激进层（数字归一化）收紧
DEFAULT_SAFE_BUDGET = 0.8
DEFAULT_AGGRESSIVE_BUDGET = 0.3


@dataclass(frozen=True)
class CleanResult:
    """清洗结果。

    ``pages`` 与输入页**一一对应**（保留页码信息），供结构切块标注引用来源；
    ``text`` 是拼接后的全文，供不需要页码的场景使用。

    ``degraded`` 表示因为"移除量超过预算"而回退（放弃归一化清洗，或整体放弃清洗）；
    上层应把它记录下来——它意味着这篇文档的噪声识别不可靠。
    """

    text: str
    removed_lines: list[tuple[str, int]]
    removed_char_ratio: float
    pages: list[str] = field(default_factory=list)
    degraded: bool = False
    degraded_reason: str = ""


def is_page_number(line: str) -> bool:
    """判断一行是否只是页码。"""
    stripped = line.strip()
    if not stripped or len(stripped) > 16:
        return False
    return any(pattern.match(stripped) for pattern in _PAGE_NUMBER_PATTERNS)


def normalize_for_frequency(line: str, *, digits: bool = True) -> str:
    """把一行归一化成用于"跨页频率"统计的模式。

    ``digits=True`` 时把数字替换为 ``#``，用于识别"页码会变"的页脚；
    这会合并"仅数字不同"的行，因此调用方必须配合移除预算使用。
    """
    stripped = line.strip()
    return _DIGITS.sub("#", stripped) if digits else stripped


def detect_noise_lines(
    pages: Sequence[str],
    *,
    normalize_digits: bool = False,
    min_page_ratio: float = 0.4,
    min_pages: int = 4,
) -> dict[str, int]:
    """识别跨页高频重复行（页眉 / 页脚 / 水印）。

    返回 ``{归一化模式: 出现页数}``。文档页数少于 ``min_pages`` 时不判定噪声
    （样本太少，任何重复都可能是正常结构）。
    """
    page_count = len(pages)
    if page_count < min_pages:
        return {}

    counter: Counter[str] = Counter()
    for page_text in pages:
        patterns = {
            normalize_for_frequency(line, digits=normalize_digits)
            for line in page_text.splitlines()
            if line.strip()
        }
        counter.update(patterns)

    threshold = max(min_pages, int(page_count * min_page_ratio))
    return {pattern: count for pattern, count in counter.items() if count >= threshold}


def _join_raw(pages: Sequence[str]) -> str:
    """不做任何移除的拼接（清洗降级时使用）。"""
    kept = ["\n".join(ln.strip() for ln in page.splitlines() if ln.strip()) for page in pages]
    return _BLANK_LINES.sub("\n\n", "\n\n".join(p for p in kept if p)).strip()


def _remove_lines(
    pages: Sequence[str],
    noise: dict[str, int],
    *,
    normalize_digits: bool,
) -> tuple[str, list[str], list[tuple[str, int]], float]:
    """按给定噪声模式移除行与页码。

    返回 (全文, 逐页文本, 被移除行, 移除字符占比)。逐页文本与输入页一一对应，
    这样页码信息不会在清洗阶段丢失。
    """
    page_texts: list[str] = []
    removed: list[tuple[str, int]] = []
    removed_chars = 0
    total_chars = 0

    for page_text in pages:
        total_chars += len(page_text)
        kept: list[str] = []
        for raw_line in page_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if is_page_number(line):
                removed_chars += len(raw_line)
                continue
            pattern = normalize_for_frequency(line, digits=normalize_digits)
            if pattern in noise:
                removed_chars += len(raw_line)
                removed.append((line, noise[pattern]))
                continue
            kept.append(line)
        page_texts.append("\n".join(kept))

    text = _BLANK_LINES.sub("\n\n", "\n\n".join(p for p in page_texts if p)).strip()
    ratio = removed_chars / total_chars if total_chars else 0.0
    return text, page_texts, _dedupe_removed(removed, normalize_digits), ratio


def _dedupe_removed(
    removed: list[tuple[str, int]], normalize_digits: bool
) -> list[tuple[str, int]]:
    """同一噪声行只保留一条记录（保留首次出现的形态与出现页数）。"""
    seen: set[str] = set()
    deduped: list[tuple[str, int]] = []
    for line, count in removed:
        pattern = normalize_for_frequency(line, digits=normalize_digits)
        if pattern in seen:
            continue
        seen.add(pattern)
        deduped.append((line, count))
    return deduped


def clean_pages(
    pages: Sequence[str],
    *,
    min_page_ratio: float = 0.4,
    min_pages: int = 4,
    safe_budget: float = DEFAULT_SAFE_BUDGET,
    aggressive_budget: float = DEFAULT_AGGRESSIVE_BUDGET,
) -> CleanResult:
    """逐页剥离噪声行与页码，拼接为清洗后的正文。

    两级清洗，各级受不同松紧的移除预算约束（见模块 docstring）。
    """
    raw_text = _join_raw(pages)
    raw_pages = ["\n".join(ln.strip() for ln in p.splitlines() if ln.strip()) for p in pages]

    # 第 1 级（安全）：完全相同的重复行
    exact = detect_noise_lines(
        pages, normalize_digits=False, min_page_ratio=min_page_ratio, min_pages=min_pages
    )
    text_level1, pages_level1, removed_level1, ratio_level1 = _remove_lines(
        pages, exact, normalize_digits=False
    )
    if ratio_level1 > safe_budget:
        return CleanResult(
            text=raw_text,
            pages=raw_pages,
            removed_lines=[],
            removed_char_ratio=0.0,
            degraded=True,
            degraded_reason=(
                f"完全相同的重复行占比 {ratio_level1:.1%} 超过安全预算 "
                f"{safe_budget:.0%}，已放弃清洗（该文档可能高度模板化）"
            ),
        )

    # 第 2 级（激进）：数字归一化后判噪声（抓"页码会变"的页脚）
    normalized = detect_noise_lines(
        pages, normalize_digits=True, min_page_ratio=min_page_ratio, min_pages=min_pages
    )
    text_level2, pages_level2, removed_level2, ratio_level2 = _remove_lines(
        pages, normalized, normalize_digits=True
    )
    if ratio_level2 > aggressive_budget:
        return CleanResult(
            text=text_level1,
            pages=pages_level1,
            removed_lines=removed_level1,
            removed_char_ratio=ratio_level1,
            degraded=True,
            degraded_reason=(
                f"数字归一化清洗的移除占比 {ratio_level2:.1%} 超过激进预算 "
                f"{aggressive_budget:.0%}，已回退到仅移除完全相同的重复行"
            ),
        )

    return CleanResult(
        text=text_level2,
        pages=pages_level2,
        removed_lines=removed_level2,
        removed_char_ratio=ratio_level2,
    )

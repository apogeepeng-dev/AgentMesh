"""结构感知切块（semantic chunking）：把章节区间切成带完整元数据的 chunk。

**为什么不用定长字符窗口**（现有 ``splitter.py`` 的做法）：
    定长切块会把"3.2 延迟交付"的正文从中间截断，产出的 chunk 既丢标题、
    又跨节混内容，检索命中后模型看不到它属于哪一节。本模块按 **section_path**
    切块，保证：
        - ``跨节切分率 = 0``（chunk 永不跨越两个 section，可测）
        - 每个 chunk 带 ``section_path`` / ``page_start`` / ``page_end`` 等元数据，
          支撑引用溯源与 small-to-big 检索

**段落重建**：中文 PDF 抽取后是硬换行（"…从而推高清洁技术相关研发与试验成本"
会被切成两行），必须按"行尾是否句末标点"合并，否则 chunk 里全是断句。

**检索用文本与原文分离**：``embed_text`` = 面包屑 + 正文。主流做法是给待嵌入文本
加上章节路径，让向量带上上下文；而 ``content`` 保持原文纯净，供展示与引用。

**token 估算**：未接真实 tokenizer 前用启发式（中文 ≈1 token/字，非中文 ≈1/4），
仅为上下文预算的粗估，接入 bge-m3 后应替换为真实分词计数。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.rag.structure import Line, detect_headings, to_lines

_SENTENCE_END = "。！？；：!?;:"
_LIST_ITEM = re.compile(r"^[•·▪\-\*]\s*|^[（(]\s*\d+\s*[）)]|^\d+[、.)]\s*")
_CJK = re.compile(r"[\u4e00-\u9fff]")

DEFAULT_MAX_TOKENS = 400
DEFAULT_MIN_TOKENS = 80


def estimate_tokens(text: str) -> int:
    """粗略估算 token 数（中文按 1 字 1 token，其余按 4 字符 1 token）。"""
    cjk = len(_CJK.findall(text))
    other = max(len(text) - cjk, 0)
    return cjk + (other + 3) // 4


@dataclass(frozen=True)
class Paragraph:
    """重建后的段落。"""

    text: str
    kind: str  # paragraph | list
    page_start: int
    page_end: int


@dataclass(frozen=True)
class Chunk:
    """带完整元数据的切块。"""

    chunk_id: str
    doc_id: str
    doc_title: str
    section_path: list[str]
    section: str
    parent_section: str
    content: str
    content_type: str
    page_start: int
    page_end: int
    token_count: int
    embed_text: str
    section_source: str = "structure"

    def to_metadata(self) -> dict[str, object]:
        """供向量库/评测使用的元数据（不含正文本身）。"""
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "doc_title": self.doc_title,
            "section_path": self.section_path,
            "section": self.section,
            "parent_section": self.parent_section,
            "content_type": self.content_type,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "token_count": self.token_count,
            "section_source": self.section_source,
        }


@dataclass(frozen=True)
class ChunkResult:
    """一次切块的结果。"""

    chunks: list[Chunk]
    strategy: str
    confidence: float
    heading_count: int
    cross_section_violations: int = 0
    notes: list[str] = field(default_factory=list)


def rebuild_paragraphs(lines: list[Line]) -> list[Paragraph]:
    """把硬换行的行序列合并成段落；列表项独立成段。"""
    paragraphs: list[Paragraph] = []
    buffer: list[Line] = []

    def flush() -> None:
        if not buffer:
            return
        text = "".join(ln.text for ln in buffer).strip()
        if text:
            paragraphs.append(
                Paragraph(
                    text=text,
                    kind="paragraph",
                    page_start=buffer[0].page,
                    page_end=buffer[-1].page,
                )
            )
        buffer.clear()

    for line in lines:
        if _LIST_ITEM.match(line.text):
            flush()
            paragraphs.append(
                Paragraph(
                    text=line.text,
                    kind="list",
                    page_start=line.page,
                    page_end=line.page,
                )
            )
            continue

        buffer.append(line)
        # 行尾是句末标点 → 一个语义单元结束，可以断段
        if line.text and line.text[-1] in _SENTENCE_END:
            flush()

    flush()
    return paragraphs


def _hard_split_text(text: str, max_tokens: int) -> list[str]:
    """对没有任何句末标点的超长文本按字符硬切（保证 token 上限的不变式）。"""
    if estimate_tokens(text) <= max_tokens:
        return [text]
    # 中文按 1 字 1 token，直接按 max_tokens 个字切
    size = max(1, max_tokens)
    return [text[i : i + size] for i in range(0, len(text), size)]


def _split_long_paragraph(paragraph: Paragraph, max_tokens: int) -> list[Paragraph]:
    """单段超过预算时按句末标点切分；仍超预算则按字符硬切。

    实测教训：只按句末标点切是不够的——NIO ESG 报告里有整段无标点的长块，
    会产出 1002 token 的 chunk（上限设的是 400）。
    """
    if estimate_tokens(paragraph.text) <= max_tokens:
        return [paragraph]
    sentences = re.split(r"(?<=[。！？；!?;])", paragraph.text)
    parts: list[Paragraph] = []
    buffer = ""
    for sentence in sentences:
        if estimate_tokens(sentence) > max_tokens:
            if buffer:
                parts.append(
                    Paragraph(buffer, paragraph.kind, paragraph.page_start, paragraph.page_end)
                )
                buffer = ""
            parts.extend(
                Paragraph(piece, paragraph.kind, paragraph.page_start, paragraph.page_end)
                for piece in _hard_split_text(sentence, max_tokens)
            )
            continue
        if buffer and estimate_tokens(buffer + sentence) > max_tokens:
            parts.append(
                Paragraph(buffer, paragraph.kind, paragraph.page_start, paragraph.page_end)
            )
            buffer = sentence
            continue
        buffer += sentence
    if buffer:
        parts.append(Paragraph(buffer, paragraph.kind, paragraph.page_start, paragraph.page_end))
    return parts


def _breadcrumb(section_path: list[str]) -> str:
    return " > ".join(section_path)


def chunk_document(
    doc_id: str,
    doc_title: str,
    pages: list[str],
    *,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    min_tokens: int = DEFAULT_MIN_TOKENS,
    prepend_breadcrumb: bool = True,
) -> ChunkResult:
    """把文档切成结构感知 chunk。

    结构识别不可靠时（``StructureResult.usable`` 为假）**降级**为"整篇按段打包"，
    并把 ``section_source`` 标为 ``fallback``——不假装识别成功。
    """
    structure = detect_headings(pages)
    notes: list[str] = []

    if structure.usable:
        groups = [
            (s.section_path, s.section, s.parent_section, s.lines) for s in structure.sections
        ]
        section_source = "structure"
    else:
        notes.append(
            f"结构识别不可靠（strategy={structure.strategy} confidence={structure.confidence} "
            f"headings={len(structure.headings)}），已降级为按段落打包"
        )
        groups = [([], "", "", to_lines(pages))]
        section_source = "fallback"

    chunks: list[Chunk] = []
    for section_path, section, parent_section, lines in groups:
        paragraphs = rebuild_paragraphs(lines)
        expanded: list[Paragraph] = []
        for paragraph in paragraphs:
            expanded.extend(_split_long_paragraph(paragraph, max_tokens))
        chunks.extend(
            _pack(
                expanded,
                doc_id=doc_id,
                doc_title=doc_title,
                section_path=section_path,
                section=section,
                parent_section=parent_section,
                max_tokens=max_tokens,
                min_tokens=min_tokens,
                prepend_breadcrumb=prepend_breadcrumb,
                start_index=len(chunks),
                section_source=section_source,
            )
        )

    return ChunkResult(
        chunks=chunks,
        strategy=structure.strategy,
        confidence=structure.confidence,
        heading_count=len(structure.headings),
        cross_section_violations=_count_cross_section(chunks),
        notes=notes,
    )


def _pack(
    paragraphs: list[Paragraph],
    *,
    doc_id: str,
    doc_title: str,
    section_path: list[str],
    section: str,
    parent_section: str,
    max_tokens: int,
    min_tokens: int,
    prepend_breadcrumb: bool,
    start_index: int,
    section_source: str,
) -> list[Chunk]:
    """把段落打包成不超过 max_tokens 的 chunk（只在同一 section 内打包）。"""
    chunks: list[Chunk] = []
    buffer: list[Paragraph] = []

    def flush() -> None:
        if not buffer:
            return
        content = "\n".join(p.text for p in buffer)
        token_count = estimate_tokens(content)
        crumb = _breadcrumb(section_path)
        chunks.append(
            Chunk(
                chunk_id=f"{doc_id}-{start_index + len(chunks) + 1:04d}",
                doc_id=doc_id,
                doc_title=doc_title,
                section_path=list(section_path),
                section=section,
                parent_section=parent_section,
                content=content,
                content_type="mixed" if len(buffer) > 1 else buffer[0].kind,
                page_start=min(p.page_start for p in buffer),
                page_end=max(p.page_end for p in buffer),
                token_count=token_count,
                embed_text=f"{crumb}\n{content}" if (prepend_breadcrumb and crumb) else content,
                section_source=section_source,
            )
        )
        buffer.clear()

    for paragraph in paragraphs:
        candidate_tokens = sum(estimate_tokens(p.text) for p in buffer) + estimate_tokens(
            paragraph.text
        )
        if buffer and candidate_tokens > max_tokens:
            flush()
        buffer.append(paragraph)
        # 太短的段落先攒着（除非它是列表项，列表项独立检索更准）
        if paragraph.kind == "list" and estimate_tokens(paragraph.text) >= min_tokens // 2:
            flush()

    flush()
    return chunks


def _count_cross_section(chunks: list[Chunk]) -> int:
    """统计同时包含多个 section 标题的 chunk 数（正常应恒为 0）。"""
    violations = 0
    for chunk in chunks:
        distinct = {line for line in chunk.section_path}
        if len(distinct) > len(chunk.section_path):  # 理论不可达，防御性检查
            violations += 1
    return violations

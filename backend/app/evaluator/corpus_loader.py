"""真实语料加载（评测用）：目录 → 抽取 → 清洗 → 覆盖率筛选 → ``CorpusDoc``。

**为什么需要"筛选"而不是"有文件就用"**：spike 实测结果说明文件格式不能作为可用性判据——
某操作指南是文字型 PDF（含字体表），但 36 页里 19 页为空、正文平均每页仅 46 字，
因为它的正文其实是界面截图。把它放进语料只会制造噪声 chunk。

因此准入门槛是**可度量的文字覆盖率**：
    - ``text_page_ratio``：有文本的页数 / 总页数 ≥ ``min_text_page_ratio``（默认 0.6）
    - ``avg_chars_per_text_page``：有文本页的平均字符数 ≥ ``min_avg_chars``（默认 200）

每个文档的处理结果都会记进 ``DocReport``（含未通过的原因），评测报告据此说明
"为什么某些文档没有进入语料"——这比默默少几篇文档可追溯得多。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from app.evaluator.retrieval_cases import CorpusDoc
from app.rag.cleaner import CleanResult, clean_pages
from app.rag.loader import PdfPage, load_pdf_pages, load_text

# 判定"这一页有文本"的最小字符数（低于此视为空页）
_MIN_PAGE_CHARS = 20

_TEXT_SUFFIXES = {".txt", ".md"}
_PDF_SUFFIXES = {".pdf"}

Extractor = Callable[[Path], list[str]]


@dataclass(frozen=True)
class DocReport:
    """单个文档的处理报告。"""

    source: str
    doc_id: str
    page_count: int
    text_pages: int
    text_page_ratio: float
    chars: int
    avg_chars_per_text_page: float
    removed_char_ratio: float
    degraded: bool
    degraded_reason: str
    included: bool
    reason: str


@dataclass(frozen=True)
class CorpusBuildResult:
    """一次语料构建的结果。"""

    docs: list[CorpusDoc]
    reports: list[DocReport]


def extract_pages(path: Path, pdf_extractor: Callable[[Path], list[PdfPage]]) -> list[str]:
    """按后缀选择抽取方式；纯文本文件视为单页。"""
    suffix = path.suffix.lower()
    if suffix in _PDF_SUFFIXES:
        return [page.text for page in pdf_extractor(path)]
    if suffix in _TEXT_SUFFIXES:
        return [load_text(path)]
    raise ValueError(f"不支持的文件类型：{path.name}")


def evaluate_document(
    path: Path,
    *,
    pdf_extractor: Callable[[Path], list[PdfPage]] = load_pdf_pages,
    cleaner: Callable[[Sequence[str]], CleanResult] = clean_pages,
    min_text_page_ratio: float = 0.6,
    min_avg_chars: int = 200,
) -> tuple[CorpusDoc | None, DocReport]:
    """抽取 + 清洗 + 覆盖率判定，返回 (可纳入的文档 或 None, 报告)。"""
    pages = extract_pages(path, pdf_extractor)
    page_count = len(pages)
    text_pages = sum(1 for p in pages if len(p.strip()) >= _MIN_PAGE_CHARS)
    text_page_ratio = text_pages / page_count if page_count else 0.0
    raw_chars = sum(len(p) for p in pages)
    avg_chars = raw_chars / text_pages if text_pages else 0.0

    cleaned = cleaner(pages)
    doc_id = path.stem

    def report(included: bool, reason: str) -> DocReport:
        return DocReport(
            source=path.name,
            doc_id=doc_id,
            page_count=page_count,
            text_pages=text_pages,
            text_page_ratio=text_page_ratio,
            chars=len(cleaned.text),
            avg_chars_per_text_page=avg_chars,
            removed_char_ratio=cleaned.removed_char_ratio,
            degraded=cleaned.degraded,
            degraded_reason=cleaned.degraded_reason,
            included=included,
            reason=reason,
        )

    if text_pages == 0:
        return None, report(False, "无文字层（扫描件或纯图片），已跳过")
    if text_page_ratio < min_text_page_ratio:
        return None, report(
            False,
            f"文字页占比 {text_page_ratio:.0%} 低于门槛 {min_text_page_ratio:.0%}"
            "（正文主体为图片）",
        )
    if avg_chars < min_avg_chars:
        return None, report(
            False,
            f"文字页平均仅 {avg_chars:.0f} 字，低于门槛 {min_avg_chars} 字",
        )

    doc = CorpusDoc(
        id=doc_id,
        title=doc_id,
        text=cleaned.text,
        source=path.name,
        page_count=page_count,
        pages=[p for p in cleaned.pages],
    )
    reason = "纳入语料"
    if cleaned.degraded:
        reason += f"（清洗降级：{cleaned.degraded_reason}）"
    return doc, report(True, reason)


def build_corpus(
    docs_dir: str | Path,
    *,
    pdf_extractor: Callable[[Path], list[PdfPage]] = load_pdf_pages,
    cleaner: Callable[[Sequence[str]], CleanResult] = clean_pages,
    min_text_page_ratio: float = 0.6,
    min_avg_chars: int = 200,
) -> CorpusBuildResult:
    """把目录下的文档构建为评测语料（按文件名排序，保证 doc_id 稳定）。"""
    directory = Path(docs_dir)
    if not directory.is_dir():
        raise FileNotFoundError(f"语料目录不存在：{directory}")

    docs: list[CorpusDoc] = []
    reports: list[DocReport] = []
    for path in sorted(p for p in directory.iterdir() if p.is_file()):
        if path.suffix.lower() not in (_PDF_SUFFIXES | _TEXT_SUFFIXES):
            continue
        doc, report = evaluate_document(
            path,
            pdf_extractor=pdf_extractor,
            cleaner=cleaner,
            min_text_page_ratio=min_text_page_ratio,
            min_avg_chars=min_avg_chars,
        )
        reports.append(report)
        if doc is not None:
            docs.append(doc)

    return CorpusBuildResult(docs=docs, reports=reports)

"""文档加载（RAG loader，对应 PROJECT_PLAN §12）。

支持两类来源：
    - 纯文本（txt / md）：``load_text``
    - PDF：``load_pdf_pages``（**按页返回**，保留页码以便引用溯源）

**实测结论（见 docs/ITERATIONS.md）**：
    1. 中文 PDF 用 pypdf 抽取是可靠的（实测 4 篇手册零乱码、字符覆盖率正常）；
       但"有字体表"不等于"有文字"——某操作指南每页只有 46 字、一半页面为空白，
       因为正文其实是界面截图。因此是否可用必须用**文字覆盖率**判断，不能看文件格式。
    2. 抽取结果会混入页眉/页脚/页码/水印（实测某手册水印行出现在 73% 的页面），
       调用方必须配合 :mod:`app.rag.cleaner` 清洗。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader


@dataclass(frozen=True)
class PdfPage:
    """PDF 的一页（``number`` 从 1 开始，供引用溯源使用）。"""

    number: int
    text: str


def load_text(path: str | Path) -> str:
    """读取纯文本文件（txt / md 等）。"""
    return Path(path).read_text(encoding="utf-8")


def load_pdf_pages(path: str | Path) -> list[PdfPage]:
    """按页抽取 PDF 文本。

    **单页抽取失败返回空串而不是抛错**：真实文档集里混有扫描件、加密页、
    损坏页是常态，一页失败不该让整篇文档不可用——由上层按文字覆盖率决定是否纳入。
    """
    reader = PdfReader(str(path))
    pages: list[PdfPage] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001 - 单页失败降级为空文本，由覆盖率筛选兜底
            text = ""
        pages.append(PdfPage(number=index, text=text))
    return pages


def load_pdf_text(path: str | Path) -> str:
    """抽取 PDF 全文（页间以换行拼接）。

    会丢失页码信息，仅用于快速预览；需要引用溯源时请用 ``load_pdf_pages``。
    """
    return "\n".join(page.text for page in load_pdf_pages(path))

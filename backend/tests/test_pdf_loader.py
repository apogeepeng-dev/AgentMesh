"""PDF 解析层测试。

夹具 ``tests/fixtures/mini_manual.pdf`` 是**自制**的 5 页小文件（拉丁字符），
不含任何真实企业内容：每页都有一行重复"水印"与页码，用来验证
按页抽取（页码保留）与单页失败降级。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.rag import loader as loader_module
from app.rag.loader import PdfPage, load_pdf_pages, load_pdf_text, load_text

FIXTURE = Path(__file__).parent / "fixtures" / "mini_manual.pdf"
WATERMARK = "Quality Leading Strategy Watermark"


def test_fixture_exists() -> None:
    assert FIXTURE.is_file(), "夹具 PDF 缺失，解析层测试无法进行"


def test_load_pdf_pages_keeps_page_numbers() -> None:
    pages = load_pdf_pages(FIXTURE)

    assert len(pages) == 5
    assert [p.number for p in pages] == [1, 2, 3, 4, 5]


def test_load_pdf_pages_extracts_expected_text() -> None:
    pages = load_pdf_pages(FIXTURE)

    assert "Supplier application" in pages[0].text
    assert "Section 5" in pages[4].text
    # 每页都带水印与页码——这正是后续清洗要处理的对象
    assert all(WATERMARK in p.text for p in pages)
    assert "- 5 -" in pages[4].text


def test_load_pdf_text_joins_pages() -> None:
    text = load_pdf_text(FIXTURE)

    assert text.count(WATERMARK) == 5
    assert "Body line for page one" in text


def test_load_text_reads_utf8(tmp_path: Path) -> None:
    target = tmp_path / "a.md"
    target.write_text("库存 DOS 目标区间为 15 至 25 天", encoding="utf-8")

    assert load_text(target) == "库存 DOS 目标区间为 15 至 25 天"


def test_load_pdf_pages_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_pdf_pages(tmp_path / "not-there.pdf")


class _BrokenPage:
    def extract_text(self) -> str:
        raise RuntimeError("corrupt page")


class _BrokenReader:
    def __init__(self, *_args: object, **_kwargs: object) -> None:
        self.pages = [_BrokenPage(), _BrokenPage()]


def test_single_page_failure_degrades_to_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """单页抽取失败必须降级为空文本，而不是让整篇文档不可用。"""
    monkeypatch.setattr(loader_module, "PdfReader", _BrokenReader)

    pages = load_pdf_pages("ignored.pdf")

    assert pages == [PdfPage(number=1, text=""), PdfPage(number=2, text="")]

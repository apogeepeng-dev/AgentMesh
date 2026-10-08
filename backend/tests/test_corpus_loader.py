"""语料加载与覆盖率筛选测试。

两条造数原则：
    1. **多页场景必须用注入的 PDF 抽取器**——``.txt`` 被当作单页处理，
       页数相关的分支（文字页占比）用 txt 根本测不到。
    2. 每页正文字符数要够（默认门槛 200 字/页），否则会被"页均字数"规则排除，
       测试就会在错误的理由上失败。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.evaluator.corpus_loader import build_corpus, evaluate_document
from app.rag.cleaner import CleanResult
from app.rag.loader import PdfPage

# 单页 ~255 字，确保越过默认的 min_avg_chars=200
_LONG_PAGE = (
    "供应商须在提交申请时上传营业执照、IATF 16949 体系证书与 PPAP 文件包，"
    "由采购部门完成资质初筛后流转至质量部门复核，复核不通过的须写明具体的"
    "驳回理由并通知供应商补充材料。"
) * 3


class FakePdfExtractor:
    """按文件名返回预置页内容（返回 ``PdfPage``，与真实抽取器契约一致）。"""

    def __init__(self, pages_by_name: dict[str, list[str]]) -> None:
        self._pages = pages_by_name

    def __call__(self, path: Path) -> list[PdfPage]:
        texts = self._pages.get(path.name, [])
        return [PdfPage(number=i, text=t) for i, t in enumerate(texts, start=1)]


def _pdf(tmp_path: Path, name: str) -> Path:
    target = tmp_path / name
    target.write_bytes(b"%PDF-1.4 fake")
    return target


def _write_txt(directory: Path, name: str, text: str = _LONG_PAGE) -> Path:
    target = directory / name
    target.write_text(text, encoding="utf-8")
    return target


# ---------------------------------------------------------------- 纳入


def test_build_corpus_includes_healthy_document(tmp_path: Path) -> None:
    _write_txt(tmp_path, "健康文档.txt")

    result = build_corpus(tmp_path)

    assert len(result.docs) == 1
    assert result.docs[0].id == "健康文档"
    assert result.docs[0].source == "健康文档.txt"
    assert result.reports[0].included is True
    assert result.reports[0].reason == "纳入语料"


def test_build_corpus_includes_multipage_pdf(tmp_path: Path) -> None:
    _pdf(tmp_path, "手册.pdf")
    extractor = FakePdfExtractor({"手册.pdf": [_LONG_PAGE, _LONG_PAGE, _LONG_PAGE]})

    result = build_corpus(tmp_path, pdf_extractor=extractor)

    assert len(result.docs) == 1
    assert result.docs[0].page_count == 3
    assert result.reports[0].text_pages == 3
    assert result.reports[0].text_page_ratio == 1.0


# ---------------------------------------------------------------- 排除


def test_build_corpus_excludes_scanned_document(tmp_path: Path) -> None:
    """无文字层（扫描件）必须排除，且原因可追溯。"""
    _pdf(tmp_path, "扫描件.pdf")
    extractor = FakePdfExtractor({"扫描件.pdf": ["", "   ", ""]})

    result = build_corpus(tmp_path, pdf_extractor=extractor)

    assert result.docs == []
    assert result.reports[0].included is False
    assert "无文字层" in result.reports[0].reason


def test_build_corpus_excludes_image_heavy_document(tmp_path: Path) -> None:
    """文字页占比不足（正文主体是图片）必须排除。"""
    _pdf(tmp_path, "图片手册.pdf")
    extractor = FakePdfExtractor({"图片手册.pdf": [_LONG_PAGE, "", " ", "  ", ""]})

    result = build_corpus(tmp_path, pdf_extractor=extractor, min_text_page_ratio=0.6)

    assert result.docs == []
    assert result.reports[0].text_page_ratio == pytest.approx(0.2)
    assert "文字页占比" in result.reports[0].reason
    assert "低于门槛" in result.reports[0].reason


def test_build_corpus_excludes_thin_text_document(tmp_path: Path) -> None:
    """文字页字数过少（每页只有零星文字）必须排除。"""
    _pdf(tmp_path, "零星文字.pdf")
    extractor = FakePdfExtractor({"零星文字.pdf": ["第一页有三十个字符的说明文字内容占位" * 2] * 3})

    result = build_corpus(tmp_path, pdf_extractor=extractor, min_avg_chars=200)

    assert result.docs == []
    assert "平均仅" in result.reports[0].reason


def test_report_records_cleaner_degradation(tmp_path: Path) -> None:
    """清洗降级必须出现在报告里——降级意味着噪声识别不可靠。"""
    _pdf(tmp_path, "模板文档.pdf")
    # 每页只有一行、且逐页仅编号不同 → 数字归一化后全部被判噪声 → 触发回退
    pages = [f"第 {index} 步操作说明，请严格按照以下顺序执行相关动作。" for index in range(1, 7)]
    extractor = FakePdfExtractor({"模板文档.pdf": pages})

    result = build_corpus(tmp_path, pdf_extractor=extractor, min_avg_chars=10)

    assert result.reports[0].degraded is True
    assert "清洗降级" in result.reports[0].reason
    assert result.reports[0].included is True  # 降级不等于排除


# ---------------------------------------------------------------- 其它行为


def test_documents_are_sorted_and_ids_stable(tmp_path: Path) -> None:
    _write_txt(tmp_path, "B文档.txt")
    _write_txt(tmp_path, "A文档.txt")

    result = build_corpus(tmp_path)

    assert [d.id for d in result.docs] == ["A文档", "B文档"]


def test_unsupported_suffix_is_ignored(tmp_path: Path) -> None:
    (tmp_path / "readme.docx").write_text("x", encoding="utf-8")
    _write_txt(tmp_path, "正文.txt")

    result = build_corpus(tmp_path)

    assert [r.source for r in result.reports] == ["正文.txt"]


def test_missing_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        build_corpus(tmp_path / "not-there")


def test_evaluate_document_uses_injected_cleaner(tmp_path: Path) -> None:
    """清洗器可注入——便于在不动真实规则的前提下验证筛选行为。"""
    path = _write_txt(tmp_path, "注入.txt")
    calls: list[list[str]] = []

    def fake_cleaner(pages: list[str]) -> CleanResult:
        calls.append(list(pages))
        return CleanResult(text="清洗后的正文" * 40, removed_lines=[], removed_char_ratio=0.0)

    doc, report = evaluate_document(path, cleaner=fake_cleaner, min_avg_chars=100)

    assert calls and "供应商须在提交申请时" in calls[0][0]
    assert report.chars == len("清洗后的正文" * 40)
    assert doc is not None


def test_unsupported_suffix_raises(tmp_path: Path) -> None:
    target = tmp_path / "a.xlsx"
    target.write_bytes(b"x")

    with pytest.raises(ValueError, match="不支持的文件类型"):
        evaluate_document(target)

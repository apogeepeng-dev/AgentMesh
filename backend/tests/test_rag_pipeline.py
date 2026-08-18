"""RAG loader/splitter 单测。"""

from __future__ import annotations

from app.rag.loader import load_text
from app.rag.splitter import split_text


def test_load_text(tmp_path) -> None:
    path = tmp_path / "doc.txt"
    path.write_text("你好，世界", encoding="utf-8")
    assert load_text(path) == "你好，世界"


def test_split_text_with_overlap() -> None:
    chunks = split_text("abcdefghij", chunk_size=4, overlap=1)
    assert chunks == ["abcd", "defg", "ghij"]


def test_split_text_short() -> None:
    assert split_text("hi", chunk_size=10, overlap=2) == ["hi"]


def test_split_text_invalid_params() -> None:
    import pytest

    with pytest.raises(ValueError):
        split_text("abc", chunk_size=2, overlap=2)

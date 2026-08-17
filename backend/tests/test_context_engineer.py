"""ContextEngineer 单测：@file/@dir 展开 + 路径穿越防护 + 图像压缩。"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image

from app.runtime.memory.context_engineer import ContextEngineer, compress_image_to_webp


def test_expand_file_reference(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("hello world", encoding="utf-8")
    engineer = ContextEngineer(tmp_path)
    result = engineer.expand_references("read @file:note.txt please")
    assert "hello world" in result


def test_expand_dir_reference(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    engineer = ContextEngineer(tmp_path)
    result = engineer.expand_references("see @dir:.")
    assert "a.txt" in result
    assert "b.txt" in result
    assert "sub/" in result


def test_path_traversal_blocked(tmp_path: Path) -> None:
    engineer = ContextEngineer(tmp_path)
    result = engineer.expand_references("read @file:../../etc/passwd")
    assert "拒绝访问" in result


def test_missing_file(tmp_path: Path) -> None:
    engineer = ContextEngineer(tmp_path)
    result = engineer.expand_references("read @file:nope.txt")
    assert "不存在" in result


def test_file_truncation(tmp_path: Path) -> None:
    (tmp_path / "big.txt").write_text("x" * 5000, encoding="utf-8")
    engineer = ContextEngineer(tmp_path, max_file_chars=100)
    result = engineer.expand_references("read @file:big.txt")
    assert "已截断" in result


def test_compress_image_to_webp() -> None:
    img = Image.new("RGB", (2000, 1000), color="red")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    webp = compress_image_to_webp(png_bytes, max_width=1280, quality=80)
    assert webp[:4] == b"RIFF"  # webp 魔数
    assert webp[8:12] == b"WEBP"
    assert len(webp) < len(png_bytes)

    out = Image.open(io.BytesIO(webp))
    assert out.width == 1280

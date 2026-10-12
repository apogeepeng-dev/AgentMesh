"""启发式图像 Critic 单测（用 Pillow 生成合成图，不依赖网络）。"""

from __future__ import annotations

import io

from PIL import Image

from app.agents.image_critic import evaluate_image


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_invalid_bytes_not_passed() -> None:
    result = evaluate_image(b"not an image at all")
    assert result.passed is False
    assert result.score == 0.0
    assert "无法解码" in result.suggestions


def test_tiny_black_image_not_passed() -> None:
    img = Image.new("RGB", (8, 8), (0, 0, 0))
    result = evaluate_image(_png_bytes(img))
    assert result.passed is False
    assert result.width == 8
    assert "尺寸过小" in result.suggestions


def test_colorful_large_image_passed() -> None:
    img = Image.new("RGB", (512, 512))
    for x in range(512):
        for y in range(512):
            img.putpixel((x, y), (x % 256, y % 256, (x + y) % 256))
    result = evaluate_image(_png_bytes(img))
    assert result.passed is True
    assert result.score >= 0.7
    assert result.suggestions == "整体合格"


def test_dark_image_flagged_brightness() -> None:
    img = Image.new("RGB", (256, 256), (2, 2, 2))  # 极暗
    result = evaluate_image(_png_bytes(img))
    assert result.brightness < 10
    assert "亮度异常" in result.suggestions

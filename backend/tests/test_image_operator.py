"""ImageOperator 单测：observe 读图片 → screenshot data URL。"""

from __future__ import annotations

from pathlib import Path

from app.operators.image import ImageOperator


async def test_observe_from_bytes() -> None:
    operator = ImageOperator(image_bytes=b"\x89PNG\r\n\x1a\n")
    obs = await operator.observe()
    assert obs.type == "screenshot"
    assert obs.content.startswith("data:image/png;base64,")


async def test_observe_from_file(tmp_path: Path) -> None:
    path = tmp_path / "img.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    operator = ImageOperator(image_path=path)
    obs = await operator.observe()
    assert obs.type == "screenshot"
    assert obs.content.startswith("data:image/png;base64,")


async def test_observe_without_source() -> None:
    operator = ImageOperator()
    obs = await operator.observe()
    assert obs.type == "text"

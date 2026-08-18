"""ImageProvider + ImageOperator.generate 单测。"""

from __future__ import annotations

from app.operators.image import ImageOperator
from app.operators.image_provider import ImageProvider
from app.runtime.operator.base import Action


class MockImageProvider(ImageProvider):
    def __init__(self, image_bytes: bytes) -> None:
        self._image_bytes = image_bytes
        self.prompts: list[str] = []

    async def generate(self, prompt: str) -> bytes:
        self.prompts.append(prompt)
        return self._image_bytes


async def test_image_operator_generates_image() -> None:
    provider = MockImageProvider(b"\x89PNG\r\n\x1a\n")
    operator = ImageOperator(provider=provider)

    result = await operator.execute(
        Action(type="generate_image", inputs={"prompt": "一只猫"})
    )

    assert result.success is True
    assert provider.prompts == ["一只猫"]

    obs = await operator.observe()
    assert obs.type == "screenshot"
    assert obs.content.startswith("data:image/png;base64,")


async def test_image_operator_without_provider_noop() -> None:
    operator = ImageOperator(image_bytes=b"\x89PNG\r\n\x1a\n")
    result = await operator.execute(Action(type="generate_image", inputs={"prompt": "x"}))
    assert result.success is True
    assert "no image provider" in result.output["note"]

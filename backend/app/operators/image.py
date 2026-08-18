"""图像执行环境（ImageOperator，对应 PROJECT_PLAN §10.2 / §13）。"""

from __future__ import annotations

from pathlib import Path

from app.operators.image_provider import ImageProvider
from app.runtime.model.content import image_bytes_to_data_url
from app.runtime.operator.base import Action, ActionResult, ActionSpace, Observation, Operator


class ImageOperator(Operator):
    """读取 / 生成图片。

    - ``observe``：优先返回刚生成的图（screenshot），否则返回初始图片/文件。
    - ``execute``：``generate_image`` 动作 → 调 ImageProvider 生成，存入内部状态。
    """

    name = "image"
    action_space = ActionSpace(actions=["generate_image", "edit_image"])

    def __init__(
        self,
        image_path: str | Path | None = None,
        image_bytes: bytes | None = None,
        provider: ImageProvider | None = None,
    ) -> None:
        self._image_path = Path(image_path) if image_path is not None else None
        self._image_bytes = image_bytes
        self._provider = provider
        self._generated: bytes | None = None

    @property
    def generated_image(self) -> bytes | None:
        """最近一次生成的图片字节（未生成则为 None）。"""
        return self._generated

    async def observe(self) -> Observation:
        if self._generated is not None:
            return Observation(
                type="screenshot",
                content=image_bytes_to_data_url(self._generated, mime="image/png"),
            )
        if self._image_bytes is not None:
            return Observation(
                type="screenshot",
                content=image_bytes_to_data_url(self._image_bytes, mime="image/png"),
            )
        if self._image_path is not None and self._image_path.exists():
            return Observation(
                type="screenshot",
                content=image_bytes_to_data_url(
                    self._image_path.read_bytes(), mime=self._mime_for(self._image_path)
                ),
            )
        return Observation(type="text", content="")

    async def execute(self, action: Action) -> ActionResult:
        if action.type == "generate_image" and self._provider is not None:
            prompt = str(action.inputs.get("prompt", ""))
            self._generated = await self._provider.generate(prompt)
            return ActionResult(success=True, output={"prompt": prompt, "generated": True})
        return ActionResult(success=True, output={"note": "no image provider wired"})

    @staticmethod
    def _mime_for(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix == ".png":
            return "image/png"
        if suffix in (".jpg", ".jpeg"):
            return "image/jpeg"
        return "image/png"

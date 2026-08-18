"""图像执行环境（ImageOperator，对应 PROJECT_PLAN §10.2）。"""

from __future__ import annotations

from pathlib import Path

from app.runtime.model.content import image_bytes_to_data_url
from app.runtime.operator.base import Action, ActionResult, ActionSpace, Observation, Operator


class ImageOperator(Operator):
    """读取/解析图片喂 VLM；生成/编辑图片（Phase 7 接 ComfyUI）。

    MVP：``observe`` 读一个图片文件或字节，返回 screenshot Observation（data URL），
    由 MessageHistory 转成 image content 喂给 VLM。
    """

    name = "image"
    action_space = ActionSpace(actions=["generate_image", "edit_image"])

    def __init__(
        self, image_path: str | Path | None = None, image_bytes: bytes | None = None
    ) -> None:
        self._image_path = Path(image_path) if image_path is not None else None
        self._image_bytes = image_bytes

    async def observe(self) -> Observation:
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
        # Phase 7 接 ComfyUI 生成/编辑；MVP 占位。
        return ActionResult(success=True, output={"note": "image generation not wired (Phase 7)"})

    @staticmethod
    def _mime_for(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix == ".png":
            return "image/png"
        if suffix in (".jpg", ".jpeg"):
            return "image/jpeg"
        return "image/png"

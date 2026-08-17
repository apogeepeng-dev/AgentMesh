"""模型抽象与内容片段（对应 tarko `model-provider` + OpenAI 兼容协议）。

关键边界：Agent 只调用 OpenAI 兼容的 `chat.completions.create`（含 stream），
图片用 `data:image/...;base64` 内联。换模型 = 换 `base_url` + `model_id`。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class AgentModel(BaseModel):
    """一个具体的模型配置（对应 tarko `AgentModel`）。"""

    id: str
    provider: str
    base_url: str | None = None
    api_key: str | None = None
    display_name: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class TextContentPart(BaseModel):
    """文本内容片段。"""

    type: Literal["text"] = "text"
    text: str


class ImageUrl(BaseModel):
    """图片 URL（data URL）。"""

    url: str  # data:image/...;base64,...


class ImageContentPart(BaseModel):
    """图片内容片段。"""

    type: Literal["image_url"] = "image_url"
    image_url: ImageUrl


# 一条消息的 content 可以是纯文本或内容片段列表
ContentPart = TextContentPart | ImageContentPart

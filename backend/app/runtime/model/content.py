"""多模态消息内容构建（对应 PROJECT_PLAN §19.2 ContentPart / image content）。"""

from __future__ import annotations

import base64
from typing import Any


def image_bytes_to_data_url(image_bytes: bytes, mime: str = "image/jpeg") -> str:
    """把图片字节编码为 data URL（base64 内联），供 image_url content 使用。"""
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def build_multimodal_user_message(text: str, image_data_urls: list[str]) -> dict[str, Any]:
    """构造一条"文本 + 多图"的 user 消息（OpenAI 多模态格式）。"""
    parts: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for url in image_data_urls:
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return {"role": "user", "content": parts}

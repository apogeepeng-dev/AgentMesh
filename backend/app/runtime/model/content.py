"""多模态消息内容构建（对应 PROJECT_PLAN §19.2 ContentPart / image content）。

它和 base.py 是配套的：base.py 用 Pydantic 定义了内容片段的类型结构，而 content.py 提供函数，
把原始数据（图片字节、文本）拼装成符合 OpenAI 多模态协议的 message 字典
"""

from __future__ import annotations

import base64
from typing import Any


def image_bytes_to_data_url(image_bytes: bytes, mime: str = "image/jpeg") -> str:
    """把图片字节编码为 data URL（base64 内联），供 image_url content 使用。"""
    # 把二进制图片编码成 base64 字节串：base64 对 OpenAI 兼容端点最友好
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def build_multimodal_user_message(text: str, image_data_urls: list[str]) -> dict[str, Any]:
    """构造一条"文本 + 多图"的 user 消息（OpenAI 多模态格式）。"""
    parts: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for url in image_data_urls:
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return {"role": "user", "content": parts}
"""
从数据库或前端上传里拿到了一张图片,此时图片还是字节流形式.
不能直接放进 JSON 发给 API。因为 HTTP 请求体是 JSON，JSON 只能放字符串，不能放二进制
1 调用image_bytes_to_data_url,把图片字节流编码成 base64 字符串，并加上 data URL 前缀。
    此时 data_url 是一个纯字符串，可以安全放进 JSON(base64 是二进制→文本的标准编码)

2 调用 build_multimodal_user_message,把文本和图片 data URL 拼成 OpenAI 多模态消息格式的字典。
3 这个字典可以直接发给 OpenAI API，API 会解析 data URL，把图片内容还原出来。
"""
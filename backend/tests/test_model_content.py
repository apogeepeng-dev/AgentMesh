"""多模态消息构建单测：图片→data URL + 文本/图片消息。"""

from __future__ import annotations

from app.runtime.model.content import build_multimodal_user_message, image_bytes_to_data_url


def test_image_bytes_to_data_url() -> None:
    url = image_bytes_to_data_url(b"\x89PNG\r\n\x1a\n", mime="image/png")
    assert url.startswith("data:image/png;base64,")


def test_build_multimodal_user_message() -> None:
    msg = build_multimodal_user_message("看图说话", ["data:image/png;base64,xxx"])
    assert msg["role"] == "user"
    parts = msg["content"]
    assert parts[0] == {"type": "text", "text": "看图说话"}
    assert parts[1]["type"] == "image_url"
    assert parts[1]["image_url"]["url"] == "data:image/png;base64,xxx"

"""真实 HTTP 图像生成 Provider（对应 PROJECT_PLAN §13）。

ImageProvider 的**真实网络实现**，两种后端模式，均通过环境变量切换：

- ``pollinations``（默认，免 key）：GET image.pollinations.ai，返回真实图片字节。
- ``openai_compatible``（需 key）：POST ``{base_url}/images/generations``，
  兼容 DashScope wanx / SiliconFlow / OpenAI 等 OpenAI 兼容图像端点。

与测试的兼容性：可注入 ``httpx`` transport（mock），生产走真实网络。
"""

from __future__ import annotations

import base64
import os
import urllib.parse

import httpx

from app.operators.image_provider import ImageProvider

DEFAULT_POLLINATIONS_URL = "https://image.pollinations.ai/prompt/{prompt}"
DEFAULT_IMAGE_SIZE = "1024x1024"


def _image_size_tuple(size: str) -> tuple[int, int]:
    """把 '1024x1024' 解析成 (宽, 高)；非法时回退默认。"""
    try:
        w, h = size.lower().split("x")
        return int(w), int(h)
    except (ValueError, AttributeError):
        return 1024, 1024


class HTTPImageProvider(ImageProvider):
    """通过 HTTP 调用真实图像生成服务。"""

    def __init__(
        self,
        backend: str = "pollinations",
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        size: str = DEFAULT_IMAGE_SIZE,
        timeout: float = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.backend = backend
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key
        self.model = model
        self.size = size
        self._client = httpx.AsyncClient(transport=transport, timeout=timeout)

    async def generate(self, prompt: str) -> bytes:
        if self.backend == "pollinations":
            return await self._generate_pollinations(prompt)
        return await self._generate_openai_compatible(prompt)

    # ---- pollinations（免 key） ----
    async def _generate_pollinations(self, prompt: str) -> bytes:
        width, height = _image_size_tuple(self.size)
        quoted = urllib.parse.quote(prompt)
        url = (
            f"{DEFAULT_POLLINATIONS_URL.format(prompt=quoted)}"
            f"?width={width}&height={height}&nologo=true"
        )
        resp = await self._client.get(url)
        resp.raise_for_status()
        return resp.content

    # ---- OpenAI 兼容 images/generations ----
    async def _generate_openai_compatible(self, prompt: str) -> bytes:
        if not self.base_url:
            raise ValueError("openai_compatible 模式需要 AGENTMESH_IMAGE_BASE_URL")
        if not self.api_key:
            raise ValueError("openai_compatible 模式需要 AGENTMESH_IMAGE_API_KEY")
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        payload: dict[str, object] = {
            "prompt": prompt,
            "size": self.size,
            "response_format": "b64_json",
        }
        if self.model:
            payload["model"] = self.model
        resp = await self._client.post(
            f"{self.base_url}/images/generations", json=payload, headers=headers
        )
        resp.raise_for_status()
        data = resp.json()
        items = (data.get("data") or [{}])[0]
        if items.get("b64_json"):
            return base64.b64decode(items["b64_json"])
        url = items.get("url")
        if url:
            img = await self._client.get(url)
            img.raise_for_status()
            return img.content
        raise RuntimeError(f"图像端点未返回 b64_json/url: {data}")

    async def close(self) -> None:
        await self._client.aclose()


def create_image_provider() -> HTTPImageProvider:
    """按环境变量构建真实图像 Provider（组合根）。

    - ``AGENTMESH_IMAGE_BACKEND``: pollinations（默认）| openai_compatible
    - ``AGENTMESH_IMAGE_BASE_URL`` / ``AGENTMESH_IMAGE_API_KEY`` / ``AGENTMESH_IMAGE_MODEL``
    - ``AGENTMESH_IMAGE_SIZE``: 默认 1024x1024
    """
    return HTTPImageProvider(
        backend=os.environ.get("AGENTMESH_IMAGE_BACKEND", "pollinations"),
        base_url=os.environ.get("AGENTMESH_IMAGE_BASE_URL"),
        api_key=os.environ.get("AGENTMESH_IMAGE_API_KEY"),
        model=os.environ.get("AGENTMESH_IMAGE_MODEL"),
        size=os.environ.get("AGENTMESH_IMAGE_SIZE", DEFAULT_IMAGE_SIZE),
    )

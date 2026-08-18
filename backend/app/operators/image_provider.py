"""图像生成 Provider 抽象（对应 PROJECT_PLAN §13）。

ComfyUI / diffusers / 云端 都实现此接口；换后端只换实现，ImageOperator 无感知。
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class ImageProvider(ABC):
    """图像生成后端抽象。"""

    @abstractmethod
    async def generate(self, prompt: str) -> bytes:
        """按 prompt 生成一张图，返回图片字节。"""

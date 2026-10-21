"""文本模型的最小 JSON 适配协议。"""

from abc import ABC, abstractmethod
from typing import Any


class TextProvider(ABC):
    @abstractmethod
    async def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        """按 schema 返回 JSON 对象。"""


class ImageProvider(ABC):
    """图像生成服务的最小异步适配协议。"""

    @abstractmethod
    async def generate(self, prompt: str, size: tuple[int, int] | str) -> bytes:
        """根据提示词生成一张有效图片。"""

    @abstractmethod
    async def edit(self, prompt: str, image: bytes, references: list[bytes]) -> bytes:
        """基于输入图片和参考图生成一张有效图片。"""

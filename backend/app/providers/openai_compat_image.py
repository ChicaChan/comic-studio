"""OpenAI 兼容图片接口的薄适配器，严格校验响应内容。"""

import base64
import json
from io import BytesIO

import httpx
from PIL import Image, UnidentifiedImageError

from app.core.config import settings
from app.providers.base import ImageProvider


def _dimensions(size: tuple[int, int] | str) -> tuple[int, int]:
    if isinstance(size, tuple):
        return size
    width, height = size.lower().split("x", 1)
    return int(width), int(height)


def crop_to_size(data: bytes, size: tuple[int, int] | str) -> bytes:
    """验证图片并按目标比例居中裁切，绝不相信服务端返回尺寸。"""
    target_width, target_height = _dimensions(size)
    try:
        with Image.open(BytesIO(data)) as source:
            source.load()
            image = source.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise ValueError("图像服务返回的内容不是有效图片") from error
    source_ratio = image.width / image.height
    target_ratio = target_width / target_height
    if source_ratio > target_ratio:
        crop_width = round(image.height * target_ratio)
        left = (image.width - crop_width) // 2
        image = image.crop((left, 0, left + crop_width, image.height))
    elif source_ratio < target_ratio:
        crop_height = round(image.width / target_ratio)
        top = (image.height - crop_height) // 2
        image = image.crop((0, top, image.width, top + crop_height))
    image = image.resize((target_width, target_height), Image.Resampling.LANCZOS)
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


class OpenAICompatImageProvider(ImageProvider):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport

    def _base(self) -> str:
        base = settings.image_base_url.rstrip("/")
        if not base or not settings.image_model:
            raise RuntimeError("IMAGE_BASE_URL 与 IMAGE_MODEL 必须配置")
        return base

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {settings.image_api_key.get_secret_value()}"}

    @staticmethod
    def _decode(response: httpx.Response) -> bytes:
        response.raise_for_status()
        try:
            payload = response.json()
            encoded = payload["data"][0]["b64_json"]
            return base64.b64decode(encoded, validate=True)
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise ValueError("图像服务响应缺少有效 b64_json") from error

    async def generate(self, prompt: str, size: tuple[int, int] | str) -> bytes:
        async with httpx.AsyncClient(timeout=120, transport=self.transport) as client:
            response = await client.post(
                f"{self._base()}/images/generations",
                headers=self._headers(),
                json={
                    "model": settings.image_model,
                    "prompt": prompt,
                    "size": size if isinstance(size, str) else f"{size[0]}x{size[1]}",
                    "response_format": "b64_json",
                },
            )
        return crop_to_size(self._decode(response), size)

    async def edit(self, prompt: str, image: bytes, references: list[bytes]) -> bytes:
        # 多图编辑使用兼容接口的 image[] 数组字段。
        field = "image[]" if references else "image"
        with Image.open(BytesIO(image)) as source:
            target = source.size
        files = [(field, ("image.png", crop_to_size(image, target), "image/png"))]
        for index, reference in enumerate(references):
            with Image.open(BytesIO(reference)) as source:
                reference_size = source.size
            files.append(
                (
                    field,
                    (
                        f"reference-{index}.png",
                        crop_to_size(reference, reference_size),
                        "image/png",
                    ),
                )
            )
        data = {
            "model": settings.image_model,
            "prompt": prompt,
            "response_format": "b64_json",
        }
        async with httpx.AsyncClient(timeout=120, transport=self.transport) as client:
            response = await client.post(
                f"{self._base()}/images/edits", headers=self._headers(), data=data, files=files
            )
        # 编辑结果使用输入图片尺寸，不能相信服务端返回比例。
        return crop_to_size(self._decode(response), target)

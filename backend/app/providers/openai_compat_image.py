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


def standard_size(target: tuple[int, int]) -> str:
    """Use GPT Image's documented presets; crop to the app dimensions locally."""
    width, height = target
    return "1024x1024" if width == height else "1536x1024" if width > height else "1024x1536"


def gpt_image_model() -> bool:
    return (
        settings.image_model.startswith("gpt-image-")
        or settings.image_model == "chatgpt-image-latest"
    )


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
        width, height = _dimensions(size)
        options = (
            {"size": standard_size((width, height)), "output_format": "png", "n": 1}
            if gpt_image_model()
            else {"size": f"{width}x{height}", "response_format": "b64_json"}
        )
        async with httpx.AsyncClient(timeout=120, transport=self.transport) as client:
            response = await client.post(
                f"{self._base()}/images/generations",
                headers=self._headers(),
                json={
                    "model": settings.image_model,
                    "prompt": prompt,
                    **options,
                },
            )
        return crop_to_size(self._decode(response), size)

    async def edit(self, prompt: str, image: bytes, references: list[bytes]) -> bytes:
        # GPT Image documents the array field even for a single reference.
        native = gpt_image_model()
        field = "image[]" if native or references else "image"
        if native:
            # Send approved source bytes as-is: avoid another lossy conversion or crop.
            files = []
            for index, raw in enumerate([image, *references]):
                with Image.open(BytesIO(raw)) as source:
                    extension = {"PNG": "png", "JPEG": "jpeg", "WEBP": "webp"}.get(source.format)
                    if extension is None:
                        raise ValueError("GPT Image 参考图必须是 PNG、JPEG 或 WebP")
                files.append((field, (f"reference-{index}.{extension}", raw, f"image/{extension}")))
            async with httpx.AsyncClient(timeout=120, transport=self.transport) as client:
                response = await client.post(
                    f"{self._base()}/images/edits",
                    headers=self._headers(),
                    data={
                        "model": settings.image_model,
                        "prompt": prompt,
                        "n": "1",
                        "output_format": "png",
                        "size": "1024x1024",
                    },
                    files=files,
                )
            # The worker performs its own normalized 768px final thumbnail independently.
            return crop_to_size(self._decode(response), (1024, 1024))
        # Legacy third-party compatibility keeps the previous input formats and sizing.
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

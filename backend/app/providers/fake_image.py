"""测试和本地开发使用的确定性图片 provider，不访问网络。"""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from app.providers.base import ImageProvider


def _size_tuple(size: tuple[int, int] | str) -> tuple[int, int]:
    if isinstance(size, tuple):
        return size
    width, height = size.lower().split("x", 1)
    return int(width), int(height)


class FakeImageProvider(ImageProvider):
    """生成带编号文字的纯色占位图，便于测试断言内容来自 mock。"""

    def __init__(self, color: tuple[int, int, int] = (245, 197, 66)):
        self.color = color
        self.calls: list[dict[str, object]] = []

    async def generate(self, prompt: str, size: tuple[int, int] | str) -> bytes:
        dimensions = _size_tuple(size)
        self.calls.append({"kind": "generate", "prompt": prompt, "size": dimensions})
        image = Image.new("RGB", dimensions, self.color)
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default()
        draw.text((24, 24), "MOCK IMAGE", fill=(20, 20, 20), font=font)
        output = BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()

    async def edit(self, prompt: str, image: bytes, references: list[bytes]) -> bytes:
        self.calls.append({"kind": "edit", "prompt": prompt, "references": len(references)})
        with Image.open(BytesIO(image)) as source:
            result = source.convert("RGB")
        output = BytesIO()
        result.save(output, format="PNG")
        return output.getvalue()

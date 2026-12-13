"""测试和本地开发使用的确定性图片 provider，不访问网络。"""

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.providers.base import ImageProvider
from app.providers.demo_stories import SCROLL
from app.providers.event_sample import sample_for_prompt
from app.providers.image_prompt import build_image_prompt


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
        if dimensions == (768, 768) and "全篇连续性" in prompt:
            sample = sample_for_prompt(prompt)
            if sample is not None:
                return sample
        # Only exact visual matches use the fixed drawing. Dialogue is composited later.
        for i, panel in enumerate(SCROLL["panels"]):
            if dimensions == (768, 768) and prompt == build_image_prompt(
                style=SCROLL["style"],
                characters=[SCROLL["character"]],
                **{k: v for k, v in panel.items() if k != "dialogue"},
            ):
                return (Path(__file__).parent / "samples" / f"scroll-{i}.png").read_bytes()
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
            result = Image.new("RGB", source.size, self.color)
            ImageDraw.Draw(result).text((10, 10), "MOCK EDIT", fill="black")
        output = BytesIO()
        result.save(output, format="PNG")
        return output.getvalue()

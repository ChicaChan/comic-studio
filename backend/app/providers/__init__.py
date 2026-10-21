"""按配置提供文本适配器。"""

from app.core.config import settings
from app.providers.base import ImageProvider, TextProvider
from app.providers.fake import FakeTextProvider
from app.providers.fake_image import FakeImageProvider


def get_text_provider() -> TextProvider:
    if settings.text_provider == "mock":
        return FakeTextProvider()
    from app.providers.openai_compat import OpenAICompatTextProvider

    return OpenAICompatTextProvider()


def get_image_provider() -> ImageProvider:
    """默认使用本地占位图，只有显式配置才启用兼容图片服务。"""
    if settings.image_provider == "mock":
        return FakeImageProvider()
    from app.providers.openai_compat_image import OpenAICompatImageProvider

    return OpenAICompatImageProvider()

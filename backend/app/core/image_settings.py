"""Public image capability flags and server-side project policy."""

from app.core.config import settings


def image_mode() -> str:
    if settings.image_provider == "mock":
        return "demo"
    if not (
        settings.image_base_url.strip()
        and settings.image_model.strip()
        and settings.image_api_key.get_secret_value().strip()
    ):
        return "unconfigured"
    return "provider"


def reference_mode() -> str:
    mode = image_mode()
    if mode == "demo":
        return "mock"
    return settings.image_reference_mode if mode == "provider" else "off"


def image_model() -> str:
    return "mock-image" if settings.image_provider == "mock" else settings.image_model


def native_lettering() -> bool:
    """Whether the image model draws Chinese speech bubbles directly into the artwork."""
    if settings.image_provider == "mock":
        return False
    if settings.image_lettering_mode == "native":
        return True
    if settings.image_lettering_mode == "overlay":
        return False
    model = settings.image_model.strip()
    return model.startswith("gpt-image-") or model == "chatgpt-image-latest"

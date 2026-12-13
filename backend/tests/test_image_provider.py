"""图片适配器仅连接 MockTransport，验证格式、尺寸和编辑请求。"""

import base64
import io
import json

import httpx
import pytest
from PIL import Image

from app.core.config import settings
from app.providers import get_image_provider
from app.providers.fake_image import FakeImageProvider
from app.providers.openai_compat_image import OpenAICompatImageProvider


def picture(size=(120, 60)):
    output = io.BytesIO()
    image = Image.new("RGB", size, "red")
    for x in range(size[0] // 3, size[0] * 2 // 3):
        for y in range(size[1]):
            image.putpixel((x, y), (0, 255, 0))
    image.save(output, format="PNG")
    return output.getvalue()


@pytest.fixture
def image_settings(monkeypatch):
    monkeypatch.setattr(settings, "image_base_url", "http://mock.local/v1/")
    monkeypatch.setattr(settings, "image_model", "mock-model")


async def test_default_mock_and_provider_selection(monkeypatch):
    monkeypatch.setattr(settings, "image_provider", "mock")
    provider = get_image_provider()
    assert isinstance(provider, FakeImageProvider)
    data = await provider.generate("占位图", "320x200")
    with Image.open(io.BytesIO(data)) as image:
        assert image.size == (320, 200) and image.format == "PNG"
    edited = await provider.edit("编辑占位图", data, [data])
    with Image.open(io.BytesIO(edited)) as image:
        assert image.size == (320, 200)
    monkeypatch.setattr(settings, "image_provider", "openai_compat")
    assert isinstance(get_image_provider(), OpenAICompatImageProvider)


@pytest.mark.parametrize("source_size", [(120, 60), (60, 120)])
async def test_generate_crops_ignored_api_size(image_settings, source_size):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(picture(source_size)).decode()}]}
        )

    provider = OpenAICompatImageProvider(transport=httpx.MockTransport(respond))
    data = await provider.generate("画面", (40, 40))
    assert requests[0].url.path == "/v1/images/generations"
    payload = json.loads(requests[0].content)
    assert payload["size"] == "40x40" and payload["response_format"] == "b64_json"
    with Image.open(io.BytesIO(data)) as image:
        assert image.size == (40, 40)
        assert image.getpixel((20, 20)) == (0, 255, 0)


@pytest.mark.parametrize("raw", [b"<html>server error</html>", b"not an image"])
async def test_encoded_non_image_is_rejected(image_settings, raw):
    provider = OpenAICompatImageProvider(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(
                200, json={"data": [{"b64_json": base64.b64encode(raw).decode()}]}
            )
        )
    )
    with pytest.raises(ValueError, match="有效图片"):
        await provider.generate("画面", "40x40")


@pytest.mark.parametrize("payload", [{}, {"data": []}, {"data": [{"b64_json": "!bad"}]}])
async def test_malformed_response_is_rejected(image_settings, payload):
    provider = OpenAICompatImageProvider(
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=payload))
    )
    with pytest.raises(ValueError, match="b64_json"):
        await provider.generate("画面", "40x40")


async def test_edit_multipart_and_target_dimensions(image_settings):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(picture((60, 120))).decode()}]}
        )

    provider = OpenAICompatImageProvider(transport=httpx.MockTransport(respond))
    data = await provider.edit("参考图编辑", picture(), [picture()])
    request = requests[0]
    assert request.url.path == "/v1/images/edits"
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert b"b64_json" in request.content
    assert request.content.count(b'name="image[]"') == 2
    with Image.open(io.BytesIO(data)) as image:
        assert image.size == (120, 60)


async def test_provider_propagates_http_failure(image_settings):
    provider = OpenAICompatImageProvider(
        transport=httpx.MockTransport(lambda _request: httpx.Response(500, text="错误"))
    )
    with pytest.raises(httpx.HTTPStatusError):
        await provider.generate("画面", "40x40")


async def test_sunburst_native_wire_parameters_and_square_normalization(
    image_settings, monkeypatch
):
    from email import policy
    from email.parser import BytesParser

    model = "gpt-image-2.6-sunburst"
    monkeypatch.setattr(settings, "image_model", model)
    requests = []
    source = picture((120, 60))

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(source).decode()}]})

    provider = OpenAICompatImageProvider(transport=httpx.MockTransport(respond))
    generated = await provider.generate("画面", (768, 768))
    assert requests[0].url.path == "/v1/images/generations"
    assert json.loads(requests[0].content) == {
        "model": model,
        "prompt": "画面",
        "size": "1024x1024",
        "output_format": "png",
        "n": 1,
    }
    assert Image.open(io.BytesIO(generated)).size == (768, 768)
    edited = await provider.edit("换镜头，不换角色", source, [])
    request = requests[1]
    assert request.url.path == "/v1/images/edits"
    body = BytesParser(policy=policy.default).parsebytes(
        f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode() + request.content
    )
    parts = {
        part.get_param("name", header="content-disposition"): part for part in body.iter_parts()
    }
    assert set(parts) == {"model", "prompt", "n", "output_format", "size", "image[]"}
    assert parts["image[]"].get_payload(decode=True) == source
    assert parts["image[]"].get_content_type() == "image/png"
    assert parts["size"].get_content().strip() == "1024x1024"
    assert parts["output_format"].get_content().strip() == "png"
    assert parts["n"].get_content().strip() == "1"
    assert parts["model"].get_content().strip() == model
    assert Image.open(io.BytesIO(edited)).size == (1024, 1024)

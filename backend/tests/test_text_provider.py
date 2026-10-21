"""兼容文本服务只通过 httpx MockTransport 验证，不建立网络连接。"""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.providers.openai_compat import OpenAICompatTextProvider


@pytest.mark.parametrize(
    "responses,expected_calls,expected_value",
    [
        (
            [httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})],
            1,
            True,
        ),
        (
            [
                httpx.Response(
                    400, json={"error": {"message": "response_format json_object unsupported"}}
                ),
                httpx.Response(
                    200, json={"choices": [{"message": {"content": 'prefix {"ok": true} suffix'}}]}
                ),
            ],
            2,
            True,
        ),
    ],
)
async def test_openai_compat_json_mode_and_prompt_fallback(
    monkeypatch,
    responses,
    expected_calls,
    expected_value,
):
    monkeypatch.setattr(settings, "text_base_url", "http://mock.local/v1/")
    monkeypatch.setattr(settings, "text_model", "local-test")
    monkeypatch.setattr(settings, "text_api_key", SecretStr("local-only"))
    requests = []

    def respond(request):
        requests.append(request)
        return responses.pop(0)

    transport = httpx.MockTransport(respond)
    provider = OpenAICompatTextProvider(transport=transport)
    result = await provider.complete_json("system text", "user text", {"type": "object"})
    assert result == {"ok": expected_value}
    assert len(requests) == expected_calls
    body = json.loads(requests[0].content)
    assert requests[0].url.path == "/v1/chat/completions"
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0]["content"].startswith("system text")
    if expected_calls == 2:
        fallback = json.loads(requests[1].content)
        assert "response_format" not in fallback
        assert "JSON" in fallback["messages"][-1]["content"]


@pytest.mark.parametrize("status", [401, 429, 500, 400])
async def test_unrelated_provider_errors_do_not_trigger_fallback(monkeypatch, status):
    monkeypatch.setattr(settings, "text_base_url", "http://mock.local/v1")
    monkeypatch.setattr(settings, "text_model", "test")
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(status, json={"error": "unrelated error"})

    provider = OpenAICompatTextProvider(transport=httpx.MockTransport(respond))
    with pytest.raises(httpx.HTTPStatusError):
        await provider.complete_json("系统", "用户", {})
    assert len(calls) == 1


@pytest.mark.parametrize("content", ["没有 JSON", '{"ok": }', "[]", None])
async def test_invalid_json_or_non_object_response_is_rejected(monkeypatch, content):
    monkeypatch.setattr(settings, "text_base_url", "http://mock.local/v1")
    monkeypatch.setattr(settings, "text_model", "test")
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(
            200,
            json={"choices": [{"message": {"content": content}}]},
        )
    )
    provider = OpenAICompatTextProvider(transport=transport)
    with pytest.raises(ValueError):
        await provider.complete_json("系统", "用户", {})

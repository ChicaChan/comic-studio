"""通过 OpenAI 兼容接口完成 JSON 对话；不改变全局客户端网络策略。"""

import json
import re
from typing import Any

import httpx

from app.core.config import settings
from app.providers.base import TextProvider


class OpenAICompatTextProvider(TextProvider):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport

    async def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        base = settings.text_base_url.rstrip("/")
        if not base or not settings.text_model:
            raise RuntimeError("TEXT_BASE_URL 与 TEXT_MODEL 必须配置")
        headers = {"Authorization": f"Bearer {settings.text_api_key.get_secret_value()}"}
        constraint = "仅返回符合此 schema 的 JSON 对象：" + json.dumps(schema, ensure_ascii=False)
        messages = [
            {"role": "system", "content": f"{system}\n{constraint}"},
            {"role": "user", "content": user},
        ]
        async with httpx.AsyncClient(timeout=60, transport=self.transport) as client:
            response = await client.post(
                f"{base}/chat/completions",
                headers=headers,
                json={
                    "model": settings.text_model,
                    "messages": messages,
                    "response_format": {"type": "json_object"},
                },
            )
            unsupported = any(
                marker in response.text.casefold()
                for marker in (
                    "response_format",
                    "json_object",
                    "json mode",
                )
            )
            if response.status_code in (400, 404, 422) and unsupported:
                response = await client.post(
                    f"{base}/chat/completions",
                    headers=headers,
                    json={
                        "model": settings.text_model,
                        "messages": [
                            *messages,
                            {
                                "role": "system",
                                "content": "严格按此结构返回 JSON，不得输出代码围栏："
                                f"{json.dumps(schema, ensure_ascii=False)}",
                            },
                        ],
                    },
                )
            response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("响应 content 必须为 JSON 文本")
        try:
            result = json.loads(content)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", content, re.DOTALL)
            if match is None:
                raise ValueError("响应中未找到 JSON 对象") from None
            result = json.loads(match.group())
        if not isinstance(result, dict):
            raise ValueError("响应 JSON 顶层必须为对象")
        return result

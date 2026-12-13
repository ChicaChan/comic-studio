"""仅供本地测试的确定性模型数据，不访问网络。"""

import json
from copy import deepcopy
from typing import Any

from app.providers.base import TextProvider
from app.providers.demo_stories import DAILY, DREAM, sample_batch
from app.providers.event_demo import demo_board


class FakeTextProvider(TextProvider):
    def __init__(self, responses: list[dict[str, Any]] | None = None):
        self.responses = list(responses or [])
        self.calls: list[dict[str, Any]] = []

    async def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"system": system, "user": user, "schema": schema})
        if self.responses:
            return self.responses.pop(0)
        context = json.loads(user or "{}")
        if "event" in context:
            if "current" in context:
                return {"panels": context["current"]}
            return demo_board(context["event"])
        batch = sample_batch(context.get("tone", "脑洞"), context.get("batch", 0))
        if "pitches" in schema.get("properties", {}):
            return {"pitches": deepcopy(batch)}
        if "candidates" in schema.get("properties", {}):
            return {
                "candidates": [
                    dict(
                        title=story["title"],
                        logline=story["opening"] + story["conflict"],
                        style_prompt=story["style"],
                        beats=[p["action"] for p in story["panels"]],
                    )
                    for story in batch
                ]
            }
        selected = next((s for s in DREAM + DAILY if s["title"] == context.get("title")), DAILY[1])
        return {"panels": deepcopy(selected["panels"])}

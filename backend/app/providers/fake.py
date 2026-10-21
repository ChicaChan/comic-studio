"""仅供本地测试的确定性模型数据，不访问网络。"""

from typing import Any

from app.providers.base import TextProvider


class FakeTextProvider(TextProvider):
    def __init__(self, responses: list[dict[str, Any]] | None = None):
        self.responses = list(responses or [])
        self.calls: list[dict[str, Any]] = []

    async def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"system": system, "user": user, "schema": schema})
        if self.responses:
            return self.responses.pop(0)
        if "candidates" in schema.get("properties", {}):
            return {
                "candidates": [
                    {
                        "title": f"四格灵感 {index}",
                        "logline": "一场误会以意外善意收尾。",
                        "style_prompt": "明快的手绘线条",
                        "beats": [
                            "主角发现一封神秘来信",
                            "朋友误以为是情书",
                            "信中揭晓一张寻猫地图",
                            "猫叼着地图上的钥匙回来",
                        ],
                    }
                    for index in range(1, 4)
                ]
            }
        return {
            "panels": [
                {
                    "scene": f"场景 {index + 1}",
                    "action": "主角查看来信",
                    "expression": "疑惑地挑眉",
                    "shot": ["远景", "中景", "近景", "特写"][index],
                    "dialogue": "这是什么？",
                }
                for index in range(4)
            ]
        }

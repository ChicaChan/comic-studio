"""隔离图像实现要求与剧情描述，避免技术规格成为故事素材。"""

import json
import logging

from app.providers.prompt_constraints import (
    IMAGE_PROMPT_HARD_CONSTRAINT,
    PANEL_COMPOSITION_GUIDANCE,
)

logger = logging.getLogger(__name__)

STORY_PRODUCTION_TERMS = ("气泡", "留白", "台词", "排版", "no speech bubbles", "text overlay")


def build_technical_prompt() -> str:
    """硬约束与构图引导各自成段，均明确标记为非剧情的实现要求。"""
    return (
        f"[画面规格｜实现要求，不属于故事内容]\n{IMAGE_PROMPT_HARD_CONSTRAINT}\n\n"
        f"[构图要求｜实现要求，不属于故事内容]\n{PANEL_COMPOSITION_GUIDANCE}"
    )


def build_story_prompt(
    *,
    style: str,
    scene: str,
    action: str,
    expression: str,
    shot: str,
    characters: list[dict[str, str]],
) -> str:
    """仅序列化画面剧情；检测制作术语并告警，不静默改写用户内容。"""
    for field, value in {
        "scene": scene,
        "action": action,
        "expression": expression,
        "shot": shot,
    }.items():
        terms = [term for term in STORY_PRODUCTION_TERMS if term in value.casefold()]
        if terms:
            logger.warning(
                "图像剧情字段 %s 含制作术语：%s，可能污染故事内容",
                field,
                "、".join(terms),
                extra={"story_field": field, "production_terms": terms},
            )
    story = json.dumps(
        {
            "style": style,
            "scene": scene,
            "action": action,
            "expression": expression,
            "shot": shot,
            "characters": characters,
        },
        ensure_ascii=False,
        indent=2,
    )
    return f"[剧情内容｜据此绘制画面]\n{story}"


def build_image_prompt(
    *,
    style: str,
    scene: str,
    action: str,
    expression: str,
    shot: str,
    characters: list[dict[str, str]],
) -> str:
    """当前图像协议无独立负面提示字段，按明确标签拼装最终提示词。"""
    technical = build_technical_prompt()
    story = build_story_prompt(
        style=style,
        scene=scene,
        action=action,
        expression=expression,
        shot=shot,
        characters=characters,
    )
    return (
        f"{technical}\n\n{story}\n\n"
        "[禁止事项]\n"
        "以上「画面规格」「构图要求」是实现细节。\n"
        "不得出现在角色的动作、表情、台词、内心独白或任何故事内容中。\n"
        "角色不应该讨论气泡、留白、排版或任何制作流程。"
    )

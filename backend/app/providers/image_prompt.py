"""隔离图像实现要求与剧情描述，避免技术规格成为故事素材。"""

import json
import logging

from app.providers.prompt_constraints import (
    IMAGE_PROMPT_HARD_CONSTRAINT,
    PANEL_COMPOSITION_GUIDANCE,
)

logger = logging.getLogger(__name__)

STORY_PRODUCTION_TERMS = ("气泡", "留白", "台词", "排版", "no speech bubbles", "text overlay")
NATIVE_LETTERING_MARKER = "[原生漫画对白与气泡]"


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


def build_native_comic_prompt(
    *,
    style: str,
    scene: str,
    action: str,
    expression: str,
    shot: str,
    characters: list[dict[str, str]],
    dialogue: str = "",
    reply: str = "",
    include_lettering: bool = True,
) -> str:
    """面向 GPT-Image-2.6 等原生多模态模型的自然语言漫画分镜提示词。"""
    cast_lines = "\n".join(
        f"- {c['name']}：{c['appearance_anchor']}"
        for c in characters
        if c.get("appearance_anchor")
    )
    parts = [
        f"画风与质感：{style}。充分发挥电影级自然光影、景深层次、真实生活环境细节与材质质感，构图自由有张力，不要刻意留大片空白。",
        f"镜头与景别：{shot}",
        f"场景环境：{scene}",
        f"人物动作：{action}",
        f"神态与微表情：{expression}",
    ]
    if cast_lines:
        parts.append(f"人物造型设定（仅绘制本镜出场人物）：\n{cast_lines}")
    if include_lettering:
        lines = [s.strip() for s in (dialogue, reply) if s and s.strip()]
        if lines:
            dialogue_block = "\n".join(f"- 「{line}」" for line in lines)
            parts.append(
                f"{NATIVE_LETTERING_MARKER}\n"
                "请将以下中文对白自然绘制进画面中的手绘漫画气泡里，气泡风格与整体画风融为一体，"
                "尾巴准确指向对应说话人，中文字迹清晰工整、零错别字、排版疏密得当；"
                "不要遮挡人物面部，可根据语气使用自然的手写感强调或轻量拟声词：\n"
                f"{dialogue_block}"
            )
        else:
            parts.append(
                f"{NATIVE_LETTERING_MARKER}\n"
                "本镜为无对白静默镜头，请勿添加任何对话气泡、字幕或多余文字，完全依靠光影、环境细节与人物微表情叙事。"
            )
    else:
        parts.append(
            "本张画面不要出现任何对话气泡、字幕、文字、水印或画框，保持完整干净的画面。"
        )
    return "\n\n".join(parts)

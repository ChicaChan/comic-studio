"""Stable visual-only prompts for a proposed reference; never include dialogue."""

from app.core.image_settings import native_lettering
from app.models import Character, Panel, Project
from app.providers.image_prompt import build_image_prompt, build_native_comic_prompt

REFERENCE_SAMPLE_KIND = "reference-sample"


def sample_prompt(project: Project, panel: Panel, characters: list[Character]) -> str:
    character_specs = [
        {"name": c.name, "appearance_anchor": c.appearance_anchor} for c in characters
    ]
    if native_lettering():
        body = build_native_comic_prompt(
            style=project.style,
            scene=panel.scene,
            action=panel.action,
            expression=panel.expression,
            shot=panel.shot,
            characters=character_specs,
            include_lettering=False,
        )
    else:
        body = build_image_prompt(
            style=project.style,
            scene=panel.scene,
            action=panel.action,
            expression=panel.expression,
            shot=panel.shot,
            characters=character_specs,
        )
    return body + (
        "\n[主参考样片] 是当前镜头的完整无字画面，不是人物表或拼图。"
        "保持当前镜头的叙事和构图，让本镜出现的主要人物尽可能辨认出五官、发型、服装与身高比例。"
        "不要添加本镜未出场的人物，不照搬真人，不绘制台词、字幕、气泡或边框。"
        "注意重复道具的形状与配色：" + project.source_event["props"]
    )

"""仅通过本地数据与模拟传输验证图像提示词分段和剧情污染告警。"""

import base64
import json
import logging

import httpx
import pytest

from app.core.config import settings
from app.providers.fake_image import FakeImageProvider
from app.providers.image_prompt import (
    build_image_prompt,
    build_story_prompt,
    build_technical_prompt,
)
from app.providers.openai_compat_image import OpenAICompatImageProvider
from app.providers.prompt_constraints import (
    IMAGE_PROMPT_HARD_CONSTRAINT,
    PANEL_COMPOSITION_GUIDANCE,
)

STORY = {
    "style": "明快的手绘线条",
    "scene": "傍晚的公园长椅旁，橘猫叼着一把黄铜钥匙回来",
    "action": "主角俯身接过橘猫送来的钥匙",
    "expression": "主角眉毛上挑，嘴角扬起",
    "shot": "近景，关注主角的手和橘猫嘴边的钥匙",
    "characters": [{"name": "主角", "appearance_anchor": "短发，红色围巾"}],
}


def test_image_prompt_sections_are_labeled():
    """按真实分段边界检查技术原文、剧情数据和禁止事项各自归位。"""
    prompt = build_image_prompt(**STORY)
    sections = prompt.split("\n\n")
    assert len(sections) == 4
    assert sections[0] == (
        f"[画面规格｜实现要求，不属于故事内容]\n{IMAGE_PROMPT_HARD_CONSTRAINT}"
    )
    assert sections[1] == (
        f"[构图要求｜实现要求，不属于故事内容]\n{PANEL_COMPOSITION_GUIDANCE}"
    )
    label, story = sections[2].split("\n", 1)
    assert label == "[剧情内容｜据此绘制画面]"
    assert json.loads(story) == STORY
    assert sections[3] == (
        "[禁止事项]\n"
        "以上「画面规格」「构图要求」是实现细节。\n"
        "不得出现在角色的动作、表情、台词、内心独白或任何故事内容中。\n"
        "角色不应该讨论气泡、留白、排版或任何制作流程。"
    )
    assert prompt.count(IMAGE_PROMPT_HARD_CONSTRAINT) == 1


def test_hard_constraint_not_in_story_segment():
    """独立剧情函数与最终剧情段一致，技术术语不被打包进剧情数据。"""
    prompt = build_image_prompt(**STORY)
    technical, remainder = prompt.split("\n\n[剧情内容｜据此绘制画面]\n", 1)
    story, _prohibitions = remainder.split("\n\n[禁止事项]\n", 1)
    assert technical == build_technical_prompt()
    assert build_story_prompt(**STORY) == f"[剧情内容｜据此绘制画面]\n{story}"
    for term in ("no speech bubbles", "text overlay", "instruction", "composition_guidance"):
        assert term not in story.casefold()
    assert IMAGE_PROMPT_HARD_CONSTRAINT in technical
    assert PANEL_COMPOSITION_GUIDANCE in technical


@pytest.mark.parametrize("term", ["气泡", "留白", "台词", "排版"])
def test_story_term_in_scene_triggers_warning(caplog, term):
    """制作术语必须成为可检索的警告记录，剧情原文仍由调用者决定如何处理。"""
    scene = f"在气泡里写台词，检查{term}"
    with caplog.at_level(logging.WARNING, logger="app.providers.image_prompt"):
        prompt = build_image_prompt(**{**STORY, "scene": scene})
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert record.levelno == logging.WARNING
    assert record.story_field == "scene"
    assert term in record.production_terms
    assert "scene" in record.message and term in record.message
    assert scene in prompt
    assert IMAGE_PROMPT_HARD_CONSTRAINT in prompt


@pytest.mark.parametrize("field", ["action", "expression", "shot"])
def test_production_term_in_other_story_fields_triggers_warning(caplog, field):
    """动作、表情和镜头同样不能无告警地携带制作要求。"""
    with caplog.at_level(logging.WARNING, logger="app.providers.image_prompt"):
        build_image_prompt(**{**STORY, field: "为排版留白"})
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert record.story_field == field
    assert record.production_terms == ["留白", "排版"]


def test_technical_sections_do_not_trigger_story_warning(caplog):
    """仅扫描输入剧情，固定技术要求不会让正常剧情每次都误报。"""
    with caplog.at_level(logging.WARNING, logger="app.providers.image_prompt"):
        build_image_prompt(**STORY)
    assert not caplog.records


@pytest.mark.parametrize("operation", ["generate", "edit"])
async def test_sectioned_prompt_reaches_compat_wire_unchanged(monkeypatch, operation):
    """兼容协议没有独立负面字段，生成与编辑均完整发送四段提示词。"""
    monkeypatch.setattr(settings, "image_base_url", "http://mock.local/v1")
    monkeypatch.setattr(settings, "image_model", "mock-image")
    png = await FakeImageProvider().generate("占位图", (16, 16))
    prompt = build_image_prompt(**STORY)
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(png).decode()}]}
        )

    provider = OpenAICompatImageProvider(transport=httpx.MockTransport(respond))
    if operation == "generate":
        await provider.generate(prompt, (16, 16))
        payload = json.loads(requests[0].content)
        assert payload["prompt"] == prompt
        assert "negative_prompt" not in payload
    else:
        await provider.edit(prompt, png, [png])
        assert prompt.encode() in requests[0].content
        assert b'name="negative_prompt"' not in requests[0].content
    assert len(requests) == 1

"""原生漫画气泡模式与电影感自然语言提示词测试。"""

from app.core.config import settings
from app.core.image_settings import native_lettering
from app.providers.image_prompt import (
    NATIVE_LETTERING_MARKER,
    build_native_comic_prompt,
)


def test_native_lettering_policy(monkeypatch):
    monkeypatch.setattr(settings, "image_provider", "mock")
    monkeypatch.setattr(settings, "image_model", "gpt-image-2.6-sunburst")
    monkeypatch.setattr(settings, "image_lettering_mode", "auto")
    assert native_lettering() is False

    monkeypatch.setattr(settings, "image_provider", "openai_compat")
    assert native_lettering() is True

    monkeypatch.setattr(settings, "image_lettering_mode", "overlay")
    assert native_lettering() is False

    monkeypatch.setattr(settings, "image_lettering_mode", "native")
    monkeypatch.setattr(settings, "image_model", "custom-model")
    assert native_lettering() is True


def test_build_native_comic_prompt_with_and_without_dialogue():
    prompt = build_native_comic_prompt(
        style="电影感现代写实插画漫画",
        scene="傍晚便利店收银台，暖黄灯光映在玻璃门上",
        action="店员把找零推过去，顺手多放了一包纸巾",
        expression="目光柔和，嘴角轻微上扬",
        shot="中近景，浅景深",
        characters=[{"name": "店员", "appearance_anchor": "深蓝围裙，短发"}],
        dialogue="外面起风了，拿着吧。",
        reply="谢谢啊。",
        include_lettering=True,
    )
    assert NATIVE_LETTERING_MARKER in prompt
    assert "外面起风了，拿着吧。" in prompt
    assert "谢谢啊。" in prompt
    assert "No speech bubbles" not in prompt

    silent = build_native_comic_prompt(
        style="电影感现代写实插画漫画",
        scene="雨后的站台",
        action="主角低头看着手机屏幕熄灭",
        expression="眼神微微发怔",
        shot="特写",
        characters=[],
        dialogue="",
        include_lettering=True,
    )
    assert NATIVE_LETTERING_MARKER in silent
    assert "无对白静默镜头" in silent

    ref = build_native_comic_prompt(
        style="电影感现代写实插画漫画",
        scene="便利店门口",
        action="主角推门而入",
        expression="神色疲惫",
        shot="中景",
        characters=[],
        include_lettering=False,
    )
    assert NATIVE_LETTERING_MARKER not in ref
    assert "不要出现任何对话气泡" in ref

"""灵感与分镜先整体验证，再在一个事务内写入全部四格。"""

import json
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ValidationError
from sqlalchemy import select

from app.api.dependencies import Database, OwnedProject
from app.api.schemas import (
    InspirationCandidate,
    InspirationResult,
    StoryboardRead,
    StoryboardResult,
)
from app.models import Character, Page, Panel
from app.providers import get_text_provider
from app.providers.base import TextProvider
from app.skills.loader import load_skills, skill_prompt

router = APIRouter(prefix="/api")
Provider = Annotated[TextProvider, Depends(get_text_provider)]


async def current_panels(project_id: int, db) -> list[Panel]:
    page = await db.scalar(select(Page).where(Page.project_id == project_id, Page.index == 0))
    if page is None:
        raise HTTPException(status_code=409, detail="项目缺少默认页面")
    panels = list(
        (
            await db.scalars(
                select(Panel)
                .where(Panel.project_id == project_id, Panel.page_id == page.id)
                .order_by(Panel.index)
            )
        ).all()
    )
    if [panel.index for panel in panels] != list(range(4)):
        raise HTTPException(status_code=409, detail="项目必须包含完整的四格")
    return panels


async def generate(provider: TextProvider, result_type: type[BaseModel], task: str, context: dict):
    schema = result_type.model_json_schema()
    system = (
        "你是中文四格漫画编剧。严格遵循下列分镜知识和 JSON schema，"
        "只返回一个完整 JSON 对象；所有字段必须填写，不得省略或补空字符串。\n"
        f"{skill_prompt()}\n任务：{task}\nJSON schema：{json.dumps(schema, ensure_ascii=False)}"
    )
    try:
        data = await provider.complete_json(system, json.dumps(context, ensure_ascii=False), schema)
        return result_type.model_validate(data)
    except (ValidationError, ValueError, TypeError, KeyError, IndexError) as error:
        # 限制错误长度，保留字段、条数等校验原因，不回显完整提示或输入内容。
        if isinstance(error, ValidationError):
            summary = json.dumps(
                error.errors(include_input=False, include_url=False),
                ensure_ascii=False,
                default=str,
            )
        else:
            summary = str(error)
        raise HTTPException(
            status_code=502, detail=f"模型返回结构不合法：{summary[:1000]}"
        ) from None
    except (httpx.HTTPError, RuntimeError):
        raise HTTPException(status_code=502, detail="文本服务调用失败") from None


@router.get("/skills")
async def list_skills():
    return load_skills()


@router.post("/projects/{project_id}/inspiration", response_model=InspirationResult)
async def inspiration(project: OwnedProject, provider: Provider):
    return await generate(
        provider,
        InspirationResult,
        "生成恰好 3 个候选，每个有恰好 4 个节拍",
        {
            "title": project.title,
            "genre": project.genre,
            "style": project.style,
            "language": project.language,
        },
    )


@router.post("/projects/{project_id}/inspiration/apply", response_model=StoryboardRead)
async def apply_inspiration(body: InspirationCandidate, project: OwnedProject, db: Database):
    panels = await current_panels(project.id, db)
    project.title = body.title
    project.style = body.style_prompt
    for panel, beat in zip(panels, body.beats, strict=True):
        panel.scene = beat
    await db.commit()
    return {"panels": panels}


@router.post("/projects/{project_id}/storyboard", response_model=StoryboardRead)
async def storyboard(project: OwnedProject, db: Database, provider: Provider):
    panels = await current_panels(project.id, db)
    characters = (
        await db.scalars(
            select(Character).where(Character.project_id == project.id).order_by(Character.id)
        )
    ).all()
    result = await generate(
        provider,
        StoryboardResult,
        "生成恰好 4 格的完整分镜",
        {
            "title": project.title,
            "genre": project.genre,
            "style": project.style,
            "language": project.language,
            "beats": [panel.scene for panel in panels],
            "characters": [
                {"name": character.name, "appearance_anchor": character.appearance_anchor}
                for character in characters
            ],
        },
    )
    for panel, content in zip(panels, result.panels, strict=True):
        for field, value in content.model_dump().items():
            setattr(panel, field, value)
    await db.commit()
    return {"panels": panels}


@router.get("/projects/{project_id}/storyboard", response_model=StoryboardRead)
async def get_storyboard(project: OwnedProject, db: Database):
    return {"panels": await current_panels(project.id, db)}

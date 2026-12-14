"""Traceable story sources; never download an arbitrary user-provided URL."""

from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select

from app.api.creative import (
    Provider,
    current_panels,
    generate,
    lock_storyboard_write,
    read_board,
)
from app.api.dependencies import CurrentUser, Database, OwnedProject
from app.api.schemas import (
    EditSequence,
    EventBoard,
    EventInput,
    PanelContent,
    ProjectRead,
    RealEvent,
    StoryboardRead,
)
from app.core.project_formats import MAX_SHOTS
from app.models import Character, Page, Panel, Project

router = APIRouter(prefix="/api")
CATALOG = Path(__file__).resolve().parents[1] / "data" / "real_events.json"


def catalog() -> list[RealEvent]:
    try:
        entries = TypeAdapter(list[RealEvent]).validate_json(CATALOG.read_bytes())
        if len({e.id for e in entries}) != len(entries):
            raise ValueError("事件编号重复")
        return entries
    except (OSError, ValidationError, ValueError):
        raise HTTPException(status_code=503, detail="暂时无法读取事件库，请检查来源文件") from None


@router.get("/studio/events", response_model=list[RealEvent])
async def list_events(user: CurrentUser):
    return catalog()


async def store_shot(db, project_id: int, slot: int, content: PanelContent) -> Panel:
    # Append-only storage slots retain the existing DB constraints and immutable versions.
    # An event project uses a single panel per page. Page.index is not reading order.
    page = Page(project_id=project_id, index=slot, layout="2x2")
    db.add(page)
    await db.flush()
    panel = Panel(project_id=project_id, page_id=page.id, index=0, **content.model_dump())
    db.add(panel)
    await db.flush()
    return panel


async def adapt(event: RealEvent, db, user, provider):
    style = (
        "电影感现代写实插画漫画，细腻自然光影与景深层次，真实生活环境细节与材质质感，"
        "手绘线条与柔和色彩过渡，人物微表情和眼神戏丰富"
    )
    result = await generate(
        provider,
        EventBoard,
        f"你是一位擅长现实主义生活流漫画的编剧与分镜导演。"
        f"将这件真实事件改编为 2–{MAX_SHOTS} 镜的短篇连环漫画，"
        "根据故事呼吸感自然决定镜数（常见 6–10 镜，不要局限在四格，"
        "也不要写成平铺直叙的新闻流水账）。\n"
        "叙事要求：\n"
        "1. 好故事来源于生活：深挖事件里真实的人情世故、微妙尴尬、"
        "生活细节或身份反差，不要浮夸狗血，也不要说教或端水升华。\n"
        "2. 节奏与镜头感：第一镜直接切入有画面感的反常细节或生活冲突；"
        "中段交替使用全景、中景、手部/物件特写与无对白的静默反应镜，"
        "拉开情绪张力；结尾落在耐人寻味的生活余韵、微妙反转或真实情绪落点。\n"
        "3. 对白克制真实：口语化、有潜台词和人物性格，"
        "绝不复述画面已经演出的内容，也不要像新闻播报；"
        "适合留白的反应镜可把 dialogue 留空。\n"
        "4. beats 只是改编灵感而非新闻证据；每镜写清具体环境光影、"
        "单一可绘制动作、细腻眉眼微表情、景别与构图焦点；"
        "仅在本镜需要时出现人物与道具，不要复述标题。",
        {"event": event.model_dump(), "style": style},
    )
    project = Project(
        owner_id=user.id,
        title=event.title,
        idea=event.adaptation_hook,
        format="event_story",
        genre="真实事件改编",
        style=style,
        source_event=event.model_dump(),
    )
    db.add(project)
    await db.flush()
    db.add(Character(project_id=project.id, name="全篇角色设定", appearance_anchor=event.cast))
    shots = [await store_shot(db, project.id, i, panel) for i, panel in enumerate(result.panels)]
    project.shot_order = [panel.id for panel in shots]
    await db.commit()
    return project


@router.post("/studio/events/{event_id}/adapt", response_model=ProjectRead, status_code=201)
async def adapt_catalog_event(event_id: str, db: Database, user: CurrentUser, provider: Provider):
    event = next((entry for entry in catalog() if entry.id == event_id), None)
    if event is None:
        raise HTTPException(status_code=404, detail="事件已移除，请刷新事件库")
    return await adapt(event, db, user, provider)


@router.post("/studio/events/import", response_model=ProjectRead, status_code=201)
async def import_event(body: EventInput, db: Database, user: CurrentUser, provider: Provider):
    # Private to the resulting project; never inject user submissions into the shared catalog.
    event = RealEvent(id=f"private-{uuid4().hex}", **body.model_dump())
    return await adapt(event, db, user, provider)


@router.post("/projects/{project_id}/sequence", response_model=StoryboardRead)
async def sequence(body: EditSequence, project: OwnedProject, db: Database):
    if project.format != "event_story":
        raise HTTPException(status_code=409, detail="经典四格保留固定格数")
    await lock_storyboard_write(project.id, db)
    panels = await current_panels(project.id, db)
    order = [panel.id for panel in panels]
    if body.expected != order:
        raise HTTPException(status_code=409, detail="镜头顺序已变化，请刷新后再操作")
    if body.panel_id not in order:
        raise HTTPException(status_code=404, detail="镜头不存在")
    at = order.index(body.panel_id)
    if body.operation == "insert":
        if len(order) >= MAX_SHOTS:
            raise HTTPException(status_code=422, detail=f"单篇最多 {MAX_SHOTS} 镜")
        last = await db.scalar(select(func.max(Page.index)).where(Page.project_id == project.id))
        # Start with a reaction shot in the same setting; no old artwork is copied.
        content = PanelContent(
            scene=panels[at].scene,
            action="主角停下动作，望向刚才的方向。",
            expression="短暂停顿，眼神变化",
            shot="反应特写，主体靠右",
            dialogue="",
        )
        panels.insert(at + 1, await store_shot(db, project.id, last + 1, content))
    elif body.operation == "remove":
        if len(order) <= 2:
            raise HTTPException(status_code=422, detail="请保留至少两个镜头")
        panels.pop(at)  # Leave job, image version and render history intact.
    else:
        target = at + (1 if body.operation == "later" else -1)
        if not 0 <= target < len(order):
            raise HTTPException(status_code=422, detail="镜头已在边界")
        panels[at], panels[target] = panels[target], panels[at]
    project.shot_order = [p.id for p in panels]
    await db.commit()
    return read_board(panels)

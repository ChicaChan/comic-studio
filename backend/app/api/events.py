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
    style = "清爽彩色漫画，平涂色块，角色轮廓鲜明"
    result = await generate(
        provider,
        EventBoard,
        f"将这件事拆成 2–{MAX_SHOTS} 个有先后因果的镜头，按故事需要决定长度。"
        "beats 是改编建议，不是新闻证据。每镜写环境、行动、表情、景别和主体左右位置。"
        "仅在本镜需要时展示人物和道具；不要复述标题。对白不是新闻原话。",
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

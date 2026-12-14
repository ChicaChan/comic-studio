"""生成队列、版本回滚、台词编辑、合成和资产下载接口。"""

import hashlib
import json
from datetime import UTC, datetime, time
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select, text

from app.api.creative import current_panels, lock_storyboard_write, set_panel_content
from app.api.dependencies import CurrentUser, Database, OwnedProject
from app.api.schemas import (
    AssetRead,
    Composition,
    JobCreated,
    JobRead,
    PanelPatch,
    PanelRead,
    PanelVersionRead,
    SavedRenderRead,
    UsageRead,
)
from app.core.config import settings
from app.core.image_settings import image_mode, image_model, native_lettering, reference_mode
from app.core.storage import store_png
from app.engine.bubble import DialogueOverflowError
from app.engine.export import export_project, export_slides, render_snapshot
from app.models import (
    Asset,
    Character,
    GenerationJob,
    PageRender,
    Panel,
    PanelVersion,
    Project,
    User,
)
from app.providers.image_prompt import build_image_prompt, build_native_comic_prompt
from app.providers.openai_compat_image import crop_to_size

router = APIRouter(prefix="/api")
Idempotency = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=255, pattern=r".*\S.*")
]


async def find_panel(panel_id: int, project: Project, db) -> Panel:
    panel = await db.scalar(
        select(Panel).where(Panel.id == panel_id, Panel.project_id == project.id)
    )
    if project.format == "event_story":
        await db.refresh(project, attribute_names=["shot_order"])
        if panel_id not in (project.shot_order or []):
            raise HTTPException(status_code=404, detail="镜头已移除")
    if panel is None:
        raise HTTPException(status_code=404, detail="单格不存在")
    return panel


def panel_response(project: Project, panel: Panel):
    data = PanelRead.model_validate(panel)
    if project.format == "event_story":
        data.index = project.shot_order.index(panel.id)
    return data


def submission_key(user_id: int, key: str, suffix: str = "") -> str:
    """固定长度并包含用户作用域，避免键长溢出与跨用户任务泄露。"""
    encoded = json.dumps([user_id, key, suffix], ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


async def quota_check(owner_id: int, requested: int, db, *, queue: bool = False) -> None:
    """调用者必须持有 IMMEDIATE 写事务，使额度检查和入队成为原子操作。"""
    if requested == 0:
        return
    quota = await db.scalar(select(User.daily_quota).where(User.id == owner_id))
    today = datetime.combine(datetime.now(UTC).date(), time.min)
    calls = await db.scalar(
        select(func.count(GenerationJob.id))
        .join(Project, Project.id == GenerationJob.project_id)
        .where(Project.owner_id == owner_id, GenerationJob.created_at >= today)
    )
    if int(calls or 0) + requested > quota:
        raise HTTPException(
            status_code=429, detail=f"每日生成额度为 {quota} 个任务，今日已用 {calls}"
        )
    running = await db.scalar(
        select(func.count(GenerationJob.id))
        .join(Project, Project.id == GenerationJob.project_id)
        .where(Project.owner_id == owner_id, GenerationJob.status == "running")
    )
    # The worker enforces the running limit at claim time. A long story queues the
    # complete batch but reserves every requested shot against the daily quota.
    if int(running or 0) + (1 if queue else requested) > settings.max_concurrent_jobs:
        raise HTTPException(
            status_code=429, detail=f"同时运行上限为 {settings.max_concurrent_jobs} 个任务"
        )


async def active_reference(project: Project, db) -> int | None:
    return await db.scalar(
        select(Character.reference_asset_id)
        .where(Character.project_id == project.id, Character.approved.is_(True))
        .order_by(Character.id)
        .limit(1)
    )


def require_event_reference(reference_id: int | None) -> None:
    if image_mode() == "demo":
        return  # Explicit demo mode, never a fallback from a live edit.
    if reference_mode() != "edit":
        raise HTTPException(status_code=409, detail="事件出图需要配置可用的参考图编辑 API")
    if reference_id is None:
        raise HTTPException(status_code=409, detail="请先生成或上传并批准一张全篇主参考")


async def new_job(project: Project, panel: Panel, key: str, kind: str, db) -> GenerationJob:
    """只将画面与角色信息放入提示词，台词由本地气泡独立渲染。"""
    characters = (
        await db.scalars(
            select(Character).where(Character.project_id == project.id).order_by(Character.id)
        )
    ).all()
    reference_id = next(
        (character.reference_asset_id for character in characters if character.approved),
        None,
    )
    if project.format == "event_story":
        require_event_reference(reference_id)
    elif settings.image_provider != "mock" and settings.image_reference_mode != "edit":
        reference_id = None
    character_specs = [
        {"name": character.name, "appearance_anchor": character.appearance_anchor}
        for character in characters
    ]
    if project.format == "event_story" and native_lettering():
        prompt = build_native_comic_prompt(
            style=project.style,
            scene=panel.scene,
            action=panel.action,
            expression=panel.expression,
            shot=panel.shot,
            characters=character_specs,
            dialogue=panel.dialogue,
            reply=panel.reply,
            include_lettering=True,
        )
    else:
        prompt = build_image_prompt(
            style=project.style,
            scene=panel.scene,
            action=panel.action,
            expression=panel.expression,
            shot=panel.shot,
            characters=character_specs,
        )
    if project.format == "event_story":
        prompt += (
            "\n[全篇连续性｜仅作造型参考，不强制本镜出现]\n"
            "只画本镜需要的人物和物件；保持同一角色的五官、发型、服装、身高比例。"
            "道具形制与颜色：" + project.source_event["props"]
        )
    if reference_id:
        if project.format == "event_story":
            prompt += (
                "\n[唯一主参考] 用输入图固定人物身份、面孔、发型、服装及画风。"
                "这一镜独立绘制，不延续参考图的机位、背景或动作；只使用当前镜头的构图。"
                "主参考即使是某一镜的成图，也不能把其对白、字幕、边框带入新画面。"
            )
        else:
            name = next(c.name for c in characters if c.approved)
            prompt += f"\n仅参考输入图中「{name}」的外形与配色，按本格场景重新构图，勿照搬原图。"
    job = GenerationJob(
        project_id=project.id,
        panel_id=panel.id,
        kind=kind,
        idempotency_key=key,
        model=image_model(),
        prompt=prompt,
        reference_asset_id=reference_id,
    )
    db.add(job)
    return job


async def block_duplicate_shot_jobs(project: Project, ids: list[int], db) -> None:
    if project.format == "event_story" and ids:
        active = await db.scalar(
            select(GenerationJob.id)
            .where(
                GenerationJob.panel_id.in_(ids),
                GenerationJob.status.in_(("queued", "running")),
            )
            .limit(1)
        )
        if active is not None:
            raise HTTPException(status_code=409, detail="已在绘制，请等待当前任务完成")


async def enqueue_panel(project: Project, panel_id: int, key: str, kind: str, db) -> JobCreated:
    # 鉴权依赖仅执行读查询，SQLite 尚未开始底层写事务；此处先取得写锁。
    await db.execute(text("BEGIN IMMEDIATE"))
    try:
        panel = await find_panel(panel_id, project, db)
        existing = await db.scalar(
            select(GenerationJob).where(GenerationJob.idempotency_key == key)
        )
        if existing is not None:
            if (
                existing.project_id != project.id
                or existing.panel_id != panel.id
                or existing.kind != kind
            ):
                raise HTTPException(status_code=409, detail="幂等键已用于其他生成请求")
            result = JobCreated(job_id=existing.id, status=existing.status)
        else:
            await block_duplicate_shot_jobs(project, [panel.id], db)
            await quota_check(project.owner_id, 1, db)
            job = await new_job(project, panel, key, kind, db)
            await db.flush()
            result = JobCreated(job_id=job.id, status=job.status)
        await db.commit()
        return result
    except BaseException:
        await db.rollback()
        raise


@router.post("/projects/{project_id}/panels/{panel_id}/generate", response_model=JobCreated)
async def generate_panel(
    project: OwnedProject, panel_id: int, db: Database, idempotency_key: Idempotency
):
    return await enqueue_panel(
        project, panel_id, submission_key(project.owner_id, idempotency_key), "panel", db
    )


@router.post("/projects/{project_id}/panels/{panel_id}/regenerate", response_model=JobCreated)
async def regenerate_panel(
    project: OwnedProject, panel_id: int, db: Database, idempotency_key: Idempotency
):
    return await enqueue_panel(
        project, panel_id, submission_key(project.owner_id, idempotency_key), "regenerate", db
    )


@router.post("/projects/{project_id}/generate", response_model=list[JobCreated])
async def generate_project(project: OwnedProject, db: Database, idempotency_key: Idempotency):
    await db.execute(text("BEGIN IMMEDIATE"))
    try:
        panels = await current_panels(project.id, db)
        keys = {
            panel.id: submission_key(project.owner_id, idempotency_key, f"batch:{panel.id}")
            for panel in panels
        }
        existing = list(
            (
                await db.scalars(
                    select(GenerationJob)
                    .where(
                        GenerationJob.project_id == project.id,
                        GenerationJob.idempotency_key.in_(keys.values()),
                    )
                    .order_by(GenerationJob.panel_id)
                )
            ).all()
        )
        if existing:
            result = [JobCreated(job_id=job.id, status=job.status) for job in existing]
        else:
            # 只跳过当前选中的图。旧图还在历史中，不代表修改后的分镜已完成。
            pending = [panel for panel in panels if panel.current_version_id is None]
            await block_duplicate_shot_jobs(project, [p.id for p in pending], db)
            await quota_check(
                project.owner_id, len(pending), db, queue=project.format == "event_story"
            )
            jobs = [await new_job(project, panel, keys[panel.id], "panel", db) for panel in pending]
            await db.flush()
            result = [JobCreated(job_id=job.id, status=job.status) for job in jobs]
        await db.commit()
        return result
    except BaseException:
        await db.rollback()
        raise


@router.get("/projects/{project_id}/jobs", response_model=list[JobRead])
async def list_jobs(project: OwnedProject, db: Database):
    return (
        await db.scalars(
            select(GenerationJob)
            .where(GenerationJob.project_id == project.id)
            .order_by(GenerationJob.id)
        )
    ).all()


@router.get(
    "/projects/{project_id}/panels/{panel_id}/versions", response_model=list[PanelVersionRead]
)
async def list_versions(project: OwnedProject, panel_id: int, db: Database):
    await find_panel(panel_id, project, db)
    return (
        await db.scalars(
            select(PanelVersion)
            .where(PanelVersion.project_id == project.id, PanelVersion.panel_id == panel_id)
            .order_by(PanelVersion.id)
        )
    ).all()


@router.post(
    "/projects/{project_id}/panels/{panel_id}/versions/{version_id}/select",
    response_model=PanelRead,
)
async def select_version(project: OwnedProject, panel_id: int, version_id: int, db: Database):
    if project.format == "event_story":
        await lock_storyboard_write(project.id, db)
    panel = await find_panel(panel_id, project, db)
    version = await db.scalar(
        select(PanelVersion).where(
            PanelVersion.id == version_id,
            PanelVersion.panel_id == panel_id,
            PanelVersion.project_id == project.id,
            PanelVersion.status == "succeeded",
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="版本不存在")
    if project.format == "event_story" and version.reference_asset_id != await active_reference(
        project, db
    ):
        raise HTTPException(status_code=409, detail="此历史图使用不同的主参考，不能混入当前作品")
    if project.format == "event_story" and version.model == "approved-reference":
        await anchor_available(project, panel.id, db)
    panel.current_version_id = version.id
    await db.commit()
    return panel_response(project, panel)


async def anchor_available(project: Project, panel_id: int, db) -> None:
    other = await db.scalar(
        select(Panel.id)
        .join(PanelVersion, Panel.current_version_id == PanelVersion.id)
        .where(
            Panel.project_id == project.id,
            Panel.id != panel_id,
            Panel.id.in_(project.shot_order),
            PanelVersion.model == "approved-reference",
        )
        .limit(1)
    )
    if other is not None:
        raise HTTPException(status_code=409, detail="另一镜已使用主参考原图，请先重绘或移除那一镜")


@router.post("/projects/{project_id}/panels/{panel_id}/use-reference", response_model=PanelRead)
async def use_reference(project: OwnedProject, panel_id: int, db: Database):
    """Use the author's approved finished shot as the anchor shot, without a model call."""
    if project.format != "event_story":
        raise HTTPException(status_code=409, detail="此功能只用于事件故事")
    await lock_storyboard_write(project.id, db)
    panel = await find_panel(panel_id, project, db)
    reference_id = await active_reference(project, db)
    reference = await db.scalar(
        select(Asset).where(Asset.id == reference_id, Asset.owner_id == project.owner_id)
    )
    if reference is None:
        raise HTTPException(status_code=409, detail="请先批准一张全篇主参考")
    await anchor_available(project, panel.id, db)
    if panel.current_version_id:
        current = await db.get(PanelVersion, panel.current_version_id)
        if (
            current
            and current.model == "approved-reference"
            and current.reference_asset_id == reference_id
        ):
            return panel_response(project, panel)
    try:
        png = crop_to_size(Path(reference.storage_path).read_bytes(), (768, 768))
    except (OSError, ValueError):
        raise HTTPException(status_code=409, detail="无法读取已批准的主参考图") from None
    asset = store_png(png, project.owner_id, "panel")
    try:
        db.add(asset)
        await db.flush()
        version = PanelVersion(
            project_id=project.id,
            panel_id=panel_id,
            asset_id=asset.id,
            model="approved-reference",
            prompt="使用作者已批准的主参考原图，不调用模型",
            reference_asset_id=reference_id,
            status="succeeded",
        )
        db.add(version)
        await db.flush()
        panel.current_version_id = version.id
        await db.commit()
    except BaseException:
        await db.rollback()
        Path(asset.storage_path).unlink(missing_ok=True)
        raise
    return panel_response(project, panel)


@router.patch("/projects/{project_id}/panels/{panel_id}", response_model=PanelRead)
async def update_panel(project: OwnedProject, panel_id: int, body: PanelPatch, db: Database):
    await lock_storyboard_write(project.id, db, panel_id=panel_id)
    panel = await find_panel(panel_id, project, db)
    set_panel_content(panel, body.model_dump(exclude_unset=True))
    await db.commit()
    return panel_response(project, panel)


@router.get("/usage", response_model=UsageRead)
async def usage(user: CurrentUser, db: Database):
    calls, failures = (
        await db.execute(
            select(
                func.coalesce(func.sum(GenerationJob.attempts), 0),
                func.count(GenerationJob.id).filter(GenerationJob.status == "failed"),
            )
            .join(Project, Project.id == GenerationJob.project_id)
            .where(Project.owner_id == user.id)
        )
    ).one()
    return UsageRead(calls=calls, failures=failures, cost="unknown")


async def check_export_reference(project: Project, panels: list[Panel], db):
    if project.format != "event_story":
        return
    reference_id = await active_reference(project, db)
    current = [p.current_version_id for p in panels if p.current_version_id is not None]
    refs = await db.scalars(
        select(PanelVersion.reference_asset_id).where(
            PanelVersion.project_id == project.id, PanelVersion.id.in_(current)
        )
    )
    if any(value != reference_id for value in refs):
        raise HTTPException(status_code=409, detail="存在参考版本不一致的画面，请按当前主参考重绘")


@router.post("/projects/{project_id}/compose", response_model=AssetRead)
async def compose(
    project: OwnedProject,
    db: Database,
    overflow: Literal["error", "truncate"] = "error",
    vertical: bool = False,
    plan: Composition | None = None,
):
    panels = await current_panels(project.id, db)
    await check_export_reference(project, panels, db)
    if project.format == "event_story" and plan is None:
        plan = Composition(layout="strip", bubbles=["auto"] * len(panels))
    try:
        return await export_project(
            db, project, panels, overflow=overflow, vertical=vertical, plan=plan or Composition()
        )
    except DialogueOverflowError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@router.post("/projects/{project_id}/compose/slides")
async def compose_slides(
    project: OwnedProject,
    db: Database,
    plan: Composition | None = None,
    overflow: Literal["error", "truncate"] = "error",
    vertical: bool = False,
):
    panels = await current_panels(project.id, db)
    await check_export_reference(project, panels, db)
    try:
        data = await export_slides(
            db,
            project,
            panels,
            overflow=overflow,
            vertical=vertical,
            plan=plan or Composition(layout="strip", bubbles=["auto"] * len(panels)),
        )
    except DialogueOverflowError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    return Response(
        data,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="comic-slides.zip"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/projects/{project_id}/renders/latest", response_model=SavedRenderRead | None)
async def latest_render(project: OwnedProject, db: Database):
    """仅恢复与当前四格画面及台词一致的最后一张成品。"""
    panels = await current_panels(project.id, db)
    if any(panel.current_version_id is None for panel in panels):
        return None
    render = await db.scalar(
        select(PageRender)
        .join(Asset, Asset.id == PageRender.asset_id)
        .where(
            PageRender.project_id == project.id,
            PageRender.page_id == panels[0].page_id,
            Asset.owner_id == project.owner_id,
        )
        .order_by(PageRender.id.desc())
        .limit(1)
    )
    if render is None:
        return None
    data = render.layout_params
    if data.get("layout") == "mobile" and data.get("title") != project.title:
        return None
    if data.get("panels") != render_snapshot(panels):
        return None
    overflow = data.get("overflow")
    vertical = data.get("vertical")
    if overflow not in ("error", "truncate") or not isinstance(vertical, bool):
        return None
    return SavedRenderRead(
        asset_id=render.asset_id,
        overflow=overflow,
        vertical=vertical,
        layout=data.get("layout", "2x2"),
        bubbles=data.get("bubbles", ["tl"] * len(panels)),
    )


@router.get("/assets/{asset_id}")
async def download_asset(asset_id: int, user: CurrentUser, db: Database):
    asset = await db.scalar(select(Asset).where(Asset.id == asset_id, Asset.owner_id == user.id))
    if asset is None:
        raise HTTPException(status_code=404, detail="资产不存在")
    path = Path(asset.storage_path).resolve()
    if not path.is_relative_to(settings.asset_directory.resolve()) or not path.is_file():
        raise HTTPException(status_code=404, detail="资产不存在")
    return FileResponse(path, media_type=asset.mime, filename=path.name)

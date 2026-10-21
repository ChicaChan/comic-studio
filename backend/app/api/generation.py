"""生成队列、版本回滚、台词编辑、合成和资产下载接口。"""

import hashlib
import json
from datetime import UTC, datetime, time
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import func, select, text

from app.api.creative import current_panels
from app.api.dependencies import CurrentUser, Database, OwnedProject
from app.api.schemas import (
    AssetRead,
    JobCreated,
    JobRead,
    PanelPatch,
    PanelRead,
    PanelVersionRead,
    UsageRead,
)
from app.core.config import settings
from app.engine.bubble import DialogueOverflowError
from app.engine.export import export_project
from app.models import Asset, Character, GenerationJob, Panel, PanelVersion, Project, User
from app.providers.image_prompt import build_image_prompt

router = APIRouter(prefix="/api")
Idempotency = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=255, pattern=r".*\S.*")
]


async def find_panel(panel_id: int, project: Project, db) -> Panel:
    panel = await db.scalar(
        select(Panel).where(Panel.id == panel_id, Panel.project_id == project.id)
    )
    if panel is None:
        raise HTTPException(status_code=404, detail="单格不存在")
    return panel


def submission_key(user_id: int, key: str, suffix: str = "") -> str:
    """固定长度并包含用户作用域，避免键长溢出与跨用户任务泄露。"""
    encoded = json.dumps([user_id, key, suffix], ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


async def quota_check(owner_id: int, requested: int, db) -> None:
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
    if int(running or 0) + requested > settings.max_concurrent_jobs:
        raise HTTPException(
            status_code=429, detail=f"同时运行上限为 {settings.max_concurrent_jobs} 个任务"
        )


async def new_job(project: Project, panel: Panel, key: str, kind: str, db) -> GenerationJob:
    """只将画面与角色信息放入提示词，台词由本地气泡独立渲染。"""
    characters = (
        await db.scalars(
            select(Character).where(Character.project_id == project.id).order_by(Character.id)
        )
    ).all()
    reference_id = next(
        (character.reference_asset_id for character in characters if character.reference_asset_id),
        None,
    )
    prompt = build_image_prompt(
        style=project.style,
        scene=panel.scene,
        action=panel.action,
        expression=panel.expression,
        shot=panel.shot,
        characters=[
            {"name": character.name, "appearance_anchor": character.appearance_anchor}
            for character in characters
        ],
    )
    job = GenerationJob(
        project_id=project.id,
        panel_id=panel.id,
        kind=kind,
        idempotency_key=key,
        model=settings.image_model if settings.image_provider != "mock" else "mock-image",
        prompt=prompt,
        reference_asset_id=reference_id,
    )
    db.add(job)
    return job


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
            successful = set(
                (
                    await db.scalars(
                        select(PanelVersion.panel_id).where(
                            PanelVersion.project_id == project.id,
                            PanelVersion.status == "succeeded",
                        )
                    )
                ).all()
            )
            pending = [panel for panel in panels if panel.id not in successful]
            await quota_check(project.owner_id, len(pending), db)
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
    panel.current_version_id = version.id
    await db.commit()
    return panel


@router.patch("/projects/{project_id}/panels/{panel_id}", response_model=PanelRead)
async def update_panel_dialogue(
    project: OwnedProject, panel_id: int, body: PanelPatch, db: Database
):
    panel = await find_panel(panel_id, project, db)
    panel.dialogue = body.dialogue
    await db.commit()
    return panel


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


@router.post("/projects/{project_id}/compose", response_model=AssetRead)
async def compose(
    project: OwnedProject,
    db: Database,
    overflow: Literal["error", "truncate"] = "error",
    vertical: bool = False,
):
    panels = await current_panels(project.id, db)
    try:
        return await export_project(db, project, panels, overflow=overflow, vertical=vertical)
    except DialogueOverflowError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@router.get("/assets/{asset_id}")
async def download_asset(asset_id: int, user: CurrentUser, db: Database):
    asset = await db.scalar(select(Asset).where(Asset.id == asset_id, Asset.owner_id == user.id))
    if asset is None:
        raise HTTPException(status_code=404, detail="资产不存在")
    path = Path(asset.storage_path).resolve()
    if not path.is_relative_to(settings.asset_directory.resolve()) or not path.is_file():
        raise HTTPException(status_code=404, detail="资产不存在")
    return FileResponse(path, media_type=asset.mime, filename=path.name)

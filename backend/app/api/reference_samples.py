"""Explicitly bootstrap one editorial reference via the normal quota-bound image queue."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select, text, update

from app.api.characters import invalidate_changed_reference
from app.api.creative import lock_storyboard_write
from app.api.dependencies import Database, OwnedProject
from app.api.generation import (
    Idempotency,
    active_reference,
    find_panel,
    quota_check,
    submission_key,
)
from app.api.schemas import JobCreated, PanelRead, ReferenceSampleRequest
from app.core.image_settings import image_model, reference_mode
from app.models import Asset, Character, GenerationJob, PanelVersion
from app.providers.reference_sample import REFERENCE_SAMPLE_KIND, sample_prompt

router = APIRouter(prefix="/api/projects/{project_id}")


async def cast(project, db):
    rows = list(
        await db.scalars(
            select(Character).where(Character.project_id == project.id).order_by(Character.id)
        )
    )
    if not rows:
        raise HTTPException(status_code=409, detail="请先在分镜添加角色外形设定")
    return rows


def require_edit(project):
    if project.format != "event_story":
        raise HTTPException(status_code=409, detail="主参考样片仅适用于真实事件故事")
    if reference_mode() != "edit":
        raise HTTPException(
            status_code=409, detail="需要配置支持参考图编辑的图片 API 才能生成主参考样片"
        )


async def latest(project_id, db):
    return await db.scalar(
        select(GenerationJob)
        .where(GenerationJob.project_id == project_id, GenerationJob.kind == REFERENCE_SAMPLE_KIND)
        .order_by(GenerationJob.id.desc())
        .limit(1)
    )


@router.post("/reference-sample", status_code=202, response_model=JobCreated)
async def enqueue_sample(
    body: ReferenceSampleRequest, project: OwnedProject, db: Database, idempotency_key: Idempotency
):
    require_edit(project)
    # Idempotency and the latest candidate test are covered by the same SQLite write lock.
    await db.execute(text("BEGIN IMMEDIATE"))
    await db.refresh(project)
    key = submission_key(project.owner_id, idempotency_key, "reference-sample")
    existing = await db.scalar(select(GenerationJob).where(GenerationJob.idempotency_key == key))
    if existing is not None:
        if existing.project_id != project.id or existing.panel_id != body.panel_id:
            raise HTTPException(status_code=409, detail="幂等键已用于其他样片请求")
        return JobCreated(job_id=existing.id, status=existing.status)

    if await active_reference(project, db) is not None:
        raise HTTPException(status_code=409, detail="已有批准的主参考。请继续出图或手动更换参考。")
    panel = await find_panel(body.panel_id, project, db)
    characters = await cast(project, db)
    if not all(
        getattr(panel, field).strip() for field in ("scene", "action", "expression", "shot")
    ):
        raise HTTPException(status_code=409, detail="请先完善这个镜头的画面描述")
    prompt = sample_prompt(project, panel, characters)
    previous = await latest(project.id, db)
    if previous and previous.status in ("queued", "running"):
        if previous.panel_id != panel.id:
            raise HTTPException(status_code=409, detail="已有一张样片在生成，请先等它完成")
        return JobCreated(job_id=previous.id, status=previous.status)
    if body.replace_job_id is not None and (not previous or previous.id != body.replace_job_id):
        raise HTTPException(status_code=409, detail="样片已更新，请刷新后再操作")
    if previous and body.replace_job_id is None:
        if previous.panel_id == panel.id and previous.prompt == prompt:
            return JobCreated(job_id=previous.id, status=previous.status)
        raise HTTPException(status_code=409, detail="已有样片记录，请先审阅或明确选择重试")

    # No paid sample is started while any other picture job in this project is using its state.
    active = await db.scalar(
        select(GenerationJob.id)
        .where(
            GenerationJob.project_id == project.id, GenerationJob.status.in_(("queued", "running"))
        )
        .limit(1)
    )
    if active is not None:
        raise HTTPException(status_code=409, detail="有画面任务正在运行，请等任务结束")
    await quota_check(project.owner_id, 1, db)
    job = GenerationJob(
        project_id=project.id,
        panel_id=panel.id,
        kind=REFERENCE_SAMPLE_KIND,
        idempotency_key=key,
        model=image_model(),
        prompt=prompt,
    )
    db.add(job)
    await db.commit()
    return JobCreated(job_id=job.id, status=job.status)


@router.post("/reference-sample/{job_id}/approve", response_model=PanelRead)
async def approve_sample(project: OwnedProject, job_id: int, db: Database):
    require_edit(project)
    await lock_storyboard_write(project.id, db)
    await db.refresh(project)
    job = await latest(project.id, db)
    if (
        job is None
        or job.id != job_id
        or job.status != "succeeded"
        or job.candidate_asset_id is None
    ):
        raise HTTPException(status_code=404, detail="没有找到当前待审样片")
    panel = await find_panel(job.panel_id, project, db)
    reference = await active_reference(project, db)
    if reference == job.candidate_asset_id and panel.current_version_id is not None:
        # Retry an already committed approval, without rewriting a later redraw.
        return PanelRead.model_validate(panel).model_copy(
            update={"index": project.shot_order.index(panel.id)}
        )
    if reference is not None:
        raise HTTPException(status_code=409, detail="已有批准的主参考，请勿覆盖")
    characters = await cast(project, db)
    if sample_prompt(project, panel, characters) != job.prompt:
        raise HTTPException(status_code=409, detail="角色、画风或镜头已改动，请重做样片后再批准")
    asset = await db.scalar(
        select(Asset).where(
            Asset.id == job.candidate_asset_id,
            Asset.owner_id == project.owner_id,
            Asset.kind == "reference",
        )
    )
    if asset is None:
        raise HTTPException(status_code=409, detail="无法读取已生成的样片")
    await invalidate_changed_reference(project.id, asset.id, db)
    await db.execute(
        update(Character)
        .where(Character.project_id == project.id, Character.id != characters[0].id)
        .values(approved=False)
    )
    characters[0].reference_asset_id = asset.id
    characters[0].approved = True
    version = PanelVersion(
        project_id=project.id,
        panel_id=panel.id,
        asset_id=asset.id,
        model="approved-reference",
        prompt=job.prompt,
        reference_asset_id=asset.id,
        status="succeeded",
    )
    db.add(version)
    await db.flush()
    panel.current_version_id = version.id
    await db.commit()
    return PanelRead.model_validate(panel).model_copy(
        update={"index": project.shot_order.index(panel.id)}
    )

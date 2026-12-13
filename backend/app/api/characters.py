"""项目内角色管理与受限图片上传，不信任客户端文件路径或媒体声明。"""

import hashlib
import warnings
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Response, UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select, text, update

from app.api.creative import lock_storyboard_write
from app.api.dependencies import Database, OwnedProject
from app.api.schemas import AssetRead, CharacterCreate, CharacterPatch, CharacterRead, Review
from app.core.config import settings
from app.models import Asset, Character, Panel, PanelVersion, Project

router = APIRouter(prefix="/api/projects/{project_id}/characters")
UPLOAD_LIMIT = 10 * 1024 * 1024
ALLOWED_FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG"}


async def invalidate_changed_reference(project_id: int, reference_id: int | None, db) -> None:
    """Make every incompatible image pending without deleting image or job history."""
    if reference_id is None:
        # Revocation invalidates all selections, including any old demo selections.
        await db.execute(
            update(Panel).where(Panel.project_id == project_id).values(current_version_id=None)
        )
        return
    obsolete = select(PanelVersion.id).where(
        PanelVersion.project_id == project_id,
        PanelVersion.reference_asset_id.is_distinct_from(reference_id),
    )
    await db.execute(
        update(Panel)
        .where(Panel.project_id == project_id, Panel.current_version_id.in_(obsolete))
        .values(current_version_id=None)
    )


async def find_character(character_id: int, project: Project, db) -> Character:
    character = await db.scalar(
        select(Character).where(Character.id == character_id, Character.project_id == project.id)
    )
    if character is None:
        raise HTTPException(status_code=404, detail="角色不存在")
    return character


@router.post("", response_model=CharacterRead, status_code=201)
async def create_character(body: CharacterCreate, project: OwnedProject, db: Database):
    character = Character(project_id=project.id, **body.model_dump())
    db.add(character)
    await db.commit()
    return character


@router.get("", response_model=list[CharacterRead])
async def list_characters(project: OwnedProject, db: Database):
    return (
        await db.scalars(
            select(Character).where(Character.project_id == project.id).order_by(Character.id)
        )
    ).all()


@router.patch("/{character_id}", response_model=CharacterRead)
async def update_character(
    character_id: int,
    body: CharacterPatch,
    project: OwnedProject,
    db: Database,
):
    if project.format == "event_story":
        await lock_storyboard_write(project.id, db)
    character = await find_character(character_id, project, db)
    if project.format == "event_story" and character.approved:
        await invalidate_changed_reference(project.id, None, db)
    character.approved = False
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(character, field, value)
    await db.commit()
    return character


@router.delete("/{character_id}", status_code=204)
async def delete_character(character_id: int, project: OwnedProject, db: Database):
    if project.format == "event_story":
        await lock_storyboard_write(project.id, db)
    character = await find_character(character_id, project, db)
    if project.format == "event_story" and character.approved:
        await invalidate_changed_reference(project.id, None, db)
    await db.delete(character)
    await db.commit()
    return Response(status_code=204)


def inspect_image(path: Path, mime: str) -> tuple[int, int]:
    """加载实际图片，拒绝损坏、伪造格式和异常解压尺寸。"""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as picture:
                if picture.format != ALLOWED_FORMATS[mime]:
                    raise ValueError("图片内容与声明格式不一致")
                picture.verify()
            with Image.open(path) as picture:
                picture.load()
                return picture.size
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise HTTPException(status_code=415, detail="只接受有效的 PNG 或 JPEG 图片") from None


@router.post("/{character_id}/reference", response_model=AssetRead, status_code=201)
async def upload_reference(
    character_id: int,
    file: UploadFile,
    project: OwnedProject,
    db: Database,
):
    if file.content_type not in ALLOWED_FORMATS:
        raise HTTPException(status_code=415, detail="只接受 image/png 或 image/jpeg")
    directory = settings.asset_directory
    directory.mkdir(parents=True, exist_ok=True)
    extension = ".png" if file.content_type == "image/png" else ".jpg"
    path = directory / f"{uuid4().hex}{extension}"
    try:
        size = 0
        with path.open("xb") as destination:
            while chunk := await file.read(64 * 1024):
                size += len(chunk)
                if size > UPLOAD_LIMIT:
                    raise HTTPException(
                        status_code=413, detail="参考图上限为 10MB（10485760 字节）"
                    )
                destination.write(chunk)
        width, height = inspect_image(path, file.content_type)
        with path.open("rb") as source:
            sha256 = hashlib.file_digest(source, "sha256").hexdigest()
        if project.format == "event_story":
            await lock_storyboard_write(project.id, db)
        character = await find_character(character_id, project, db)
        asset = Asset(
            owner_id=project.owner_id,
            kind="reference",
            storage_path=str(path),
            mime=file.content_type,
            width=width,
            height=height,
            sha256=sha256,
            bytes=size,
        )
        db.add(asset)
        await db.flush()
        if project.format == "event_story" and character.approved:
            await invalidate_changed_reference(project.id, None, db)
        character.approved = False
        character.reference_asset_id = asset.id
        await db.commit()
        return asset
    except BaseException:
        await db.rollback()
        path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


@router.put("/{character_id}/review", response_model=CharacterRead)
async def review_reference(character_id: int, body: Review, project: OwnedProject, db: Database):
    if project.format == "event_story":
        await lock_storyboard_write(project.id, db)
    else:
        await db.execute(text("BEGIN IMMEDIATE"))
    character = await find_character(character_id, project, db)
    if character.reference_asset_id != body.asset_id:
        raise HTTPException(status_code=409, detail="参考图已更换，请刷新后核对")
    if body.approved:
        await db.execute(
            update(Character)
            .where(Character.project_id == project.id, Character.id != character_id)
            .values(approved=False)
        )
    if project.format == "event_story":
        if body.approved:
            await invalidate_changed_reference(project.id, body.asset_id, db)
        elif character.approved:
            await invalidate_changed_reference(project.id, None, db)
    character.approved = body.approved
    await db.commit()
    return character

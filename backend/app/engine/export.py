"""读取当前版本及台词，保存独立的页面资产与合成参数快照。"""

from io import BytesIO
from pathlib import Path
from typing import Literal
from zipfile import ZIP_STORED, ZipFile

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import Composition
from app.core.project_formats import canvas_size, suggested_bubble
from app.core.storage import store_png
from app.engine.bubble import DialogueOverflowError
from app.engine.layout import PanelImage, render_page
from app.models import Asset, PageRender, Panel, PanelVersion, Project
from app.providers.image_prompt import NATIVE_LETTERING_MARKER


def render_snapshot(panels: list[Panel]):
    return [
        {
            "version_id": p.current_version_id,
            "dialogue": p.dialogue,
            **({"reply": p.reply} if p.reply else {}),
        }
        for p in panels
    ]


async def current_images(
    db: AsyncSession, project: Project, panels: list[Panel], plan: Composition
) -> list[PanelImage]:
    if len(plan.bubbles) != len(panels):
        raise ValueError("分镜数量已变化，请刷新后再排版")
    images = []
    for position, panel in enumerate(panels):
        row = (
            await db.execute(
                select(Asset, PanelVersion.prompt)
                .join(PanelVersion, PanelVersion.asset_id == Asset.id)
                .where(
                    PanelVersion.id == panel.current_version_id,
                    PanelVersion.panel_id == panel.id,
                    PanelVersion.project_id == project.id,
                    PanelVersion.status == "succeeded",
                    Asset.owner_id == project.owner_id,
                )
            )
        ).first()
        if row is None:
            raise ValueError("每个镜头都需要成功的当前图像版本")
        asset, version_prompt = row
        bubble = plan.bubbles[position]
        if bubble == "auto":
            bubble = suggested_bubble(position, panel.shot)
        has_native_bubbles = NATIVE_LETTERING_MARKER in (version_prompt or "")
        images.append(
            PanelImage(
                Path(asset.storage_path).read_bytes(),
                "" if has_native_bubbles else panel.dialogue,
                bubble,
                "" if has_native_bubbles else panel.reply,
            )
        )
    return images


async def export_slides(
    db: AsyncSession,
    project: Project,
    panels: list[Panel],
    *,
    plan: Composition,
    overflow: Literal["error", "truncate"] = "error",
    vertical: bool = False,
) -> bytes:
    """Render each current shot with its own lettering; archive without changing saved renders."""
    images = await current_images(db, project, panels, plan)
    result = BytesIO()
    with ZipFile(result, "w", compression=ZIP_STORED) as archive:
        for position, image in enumerate(images, 1):
            try:
                data = await render_page(
                    [image], overflow=overflow, vertical=vertical, layout="slide"
                )
            except DialogueOverflowError:
                raise DialogueOverflowError(f"第 {position} 镜气泡台词超出容量") from None
            archive.writestr(f"{position:02}.png", data)
    return result.getvalue()


async def export_project(
    db: AsyncSession,
    project: Project,
    panels: list[Panel],
    *,
    overflow: Literal["error", "truncate"] = "error",
    vertical: bool = False,
    plan: Composition,
) -> Asset:
    width, height = canvas_size(plan.layout, len(panels))
    images = await current_images(db, project, panels, plan)
    data = await render_page(
        images, overflow=overflow, vertical=vertical, layout=plan.layout, title=project.title
    )
    asset = store_png(data, project.owner_id, "page_render")
    try:
        db.add(asset)
        await db.flush()
        db.add(
            PageRender(
                project_id=project.id,
                page_id=panels[0].page_id,
                asset_id=asset.id,
                layout_params={
                    **plan.model_dump(),
                    "width": width,
                    "height": height,
                    "vertical": vertical,
                    "overflow": overflow,
                    "title": project.title,
                    "panels": render_snapshot(panels),
                },
            )
        )
        await db.commit()
        return asset
    except BaseException:
        await db.rollback()
        Path(asset.storage_path).unlink(missing_ok=True)
        raise

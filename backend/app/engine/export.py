"""读取当前版本及台词，保存独立的页面资产与合成参数快照。"""

from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import Composition
from app.core.project_formats import CANVAS, suggested_bubble
from app.core.storage import store_png
from app.engine.layout import PanelImage, render_page
from app.models import Asset, PageRender, Panel, PanelVersion, Project


def render_snapshot(panels: list[Panel]):
    return [
        {
            "version_id": p.current_version_id,
            "dialogue": p.dialogue,
            **({"reply": p.reply} if p.reply else {}),
        }
        for p in panels
    ]


async def export_project(
    db: AsyncSession,
    project: Project,
    panels: list[Panel],
    *,
    overflow: Literal["error", "truncate"] = "error",
    vertical: bool = False,
    plan: Composition,
) -> Asset:
    images = []
    for panel in panels:
        asset = await db.scalar(
            select(Asset)
            .join(PanelVersion, PanelVersion.asset_id == Asset.id)
            .where(
                PanelVersion.id == panel.current_version_id,
                PanelVersion.panel_id == panel.id,
                PanelVersion.project_id == project.id,
                PanelVersion.status == "succeeded",
                Asset.owner_id == project.owner_id,
            )
        )
        if asset is None:
            raise ValueError("四格必须全部具有成功的当前图像版本")
        bubble = plan.bubbles[panel.index]
        if bubble == "auto":
            bubble = suggested_bubble(panel.index, panel.shot)
        images.append(
            PanelImage(Path(asset.storage_path).read_bytes(), panel.dialogue, bubble, panel.reply)
        )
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
                    "width": CANVAS[plan.layout][0],
                    "height": CANVAS[plan.layout][1],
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

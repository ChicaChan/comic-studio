"""读取当前版本及台词，保存独立的页面资产与合成参数快照。"""

from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import store_png
from app.engine.layout import PanelImage, render_page
from app.models import Asset, PageRender, Panel, PanelVersion, Project


async def export_project(
    db: AsyncSession,
    project: Project,
    panels: list[Panel],
    *,
    overflow: Literal["error", "truncate"] = "error",
    vertical: bool = False,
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
        images.append(PanelImage(Path(asset.storage_path).read_bytes(), panel.dialogue))
    data = await render_page(images, overflow=overflow, vertical=vertical)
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
                    "layout": "2x2",
                    "width": 1600,
                    "height": 1200,
                    "vertical": vertical,
                    "overflow": overflow,
                    "panels": [
                        {"version_id": panel.current_version_id, "dialogue": panel.dialogue}
                        for panel in panels
                    ],
                },
            )
        )
        await db.commit()
        return asset
    except BaseException:
        await db.rollback()
        Path(asset.storage_path).unlink(missing_ok=True)
        raise

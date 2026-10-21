"""合成结果独立存档，修改台词不需要覆盖单格图像版本。"""

from typing import Any

from sqlalchemy import JSON, ForeignKey, ForeignKeyConstraint, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.common import CreatedAtMixin, IdentityMixin


class PageRender(IdentityMixin, CreatedAtMixin, Base):
    __tablename__ = "page_render"
    __table_args__ = (
        ForeignKeyConstraint(
            ["page_id", "project_id"],
            ["page.id", "page.project_id"],
            name="fk_page_render_page_scope",
        ),
        {"comment": "页面合成输出与当时的排版参数快照"},
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project.id"), index=True, comment="补充隔离列，成图历史按项目查询"
    )
    page_id: Mapped[int] = mapped_column(
        Integer, index=True, comment="所属页面，复合外键保持项目一致"
    )
    asset_id: Mapped[int] = mapped_column(
        ForeignKey("asset.id"), index=True, comment="最终成图资产，不重复存储文件内容"
    )
    layout_params: Mapped[dict[str, Any]] = mapped_column(
        JSON, comment="合成当时的布局与台词参数快照，用于复现"
    )

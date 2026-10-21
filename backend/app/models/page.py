"""页独立于单格，保留未来多页扩展所需顺序。"""

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.common import CreatedAtMixin, IdentityMixin


class Page(IdentityMixin, CreatedAtMixin, Base):
    __tablename__ = "page"
    __table_args__ = (
        UniqueConstraint("project_id", "index", name="uq_page_project_index"),
        UniqueConstraint("id", "project_id", name="uq_page_id_project"),
        CheckConstraint('"index" >= 0', name="index_nonnegative"),
        CheckConstraint("layout = '2x2'", name="layout_fixed_2x2"),
        {"comment": "项目内有序页面；P0 的版式严格限定为 2×2"},
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project.id"), index=True, comment="页面查询始终限定在已鉴权项目内"
    )
    index: Mapped[int] = mapped_column(Integer, comment="从零开始的项目内页序，不能重复")
    layout: Mapped[str] = mapped_column(
        String(16), default="2x2", server_default="2x2", comment="固定布局，防止越界扩展任意版式"
    )

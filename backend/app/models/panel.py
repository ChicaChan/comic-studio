"""单格保存可编辑台词与当前版本指针，图像历史另表只追加。"""

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.common import CreatedAtMixin, IdentityMixin


class Panel(IdentityMixin, CreatedAtMixin, Base):
    __tablename__ = "panel"
    __table_args__ = (
        ForeignKeyConstraint(
            ["page_id", "project_id"], ["page.id", "page.project_id"], name="fk_panel_page_scope"
        ),
        ForeignKeyConstraint(
            ["current_version_id", "id"],
            ["panel_version.id", "panel_version.panel_id"],
            name="fk_panel_current_version_own_panel",
            # 循环外键仅影响 DDL 排序；SQLite 创建表时仍会内联该约束。
            use_alter=True,
        ),
        UniqueConstraint("page_id", "index", name="uq_panel_page_index"),
        UniqueConstraint("id", "project_id", name="uq_panel_id_project"),
        CheckConstraint('"index" BETWEEN 0 AND 3', name="index_four_panels"),
        {"comment": "一格的结构化分镜、可编辑台词和可回滚的当前版本指针"},
    )

    # 主键同时参与当前版本的循环外键，仍须由 SQLite 自增分配。
    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement="ignore_fk", comment="稳定主键，供外键引用"
    )
    project_id: Mapped[int] = mapped_column(
        ForeignKey("project.id"), index=True, comment="补充隔离列，单格查询不依赖裸 ID"
    )
    page_id: Mapped[int] = mapped_column(Integer, index=True, comment="复合外键保证页面属于同项目")
    index: Mapped[int] = mapped_column(Integer, comment="从零开始的格序，限制为四个位置")
    scene: Mapped[str] = mapped_column(Text, comment="场景描述")
    action: Mapped[str] = mapped_column(Text, comment="动作描述")
    expression: Mapped[str] = mapped_column(Text, comment="表情描述")
    shot: Mapped[str] = mapped_column(String(100), comment="镜头描述")
    dialogue: Mapped[str] = mapped_column(Text, comment="独立台词，未来由排版引擎叠加")
    reply: Mapped[str] = mapped_column(Text, default="", server_default="")
    current_version_id: Mapped[int | None] = mapped_column(
        Integer, index=True, comment="只允许指向本格历史，切换指针即可回滚"
    )

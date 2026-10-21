"""不可变的图像版本；数据库触发器阻止更新或删除已有历史。"""

from sqlalchemy import ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.common import CreatedAtMixin, IdentityMixin


class PanelVersion(IdentityMixin, CreatedAtMixin, Base):
    __tablename__ = "panel_version"
    __table_args__ = (
        ForeignKeyConstraint(
            ["panel_id", "project_id"],
            ["panel.id", "panel.project_id"],
            name="fk_panel_version_panel_scope",
        ),
        UniqueConstraint("id", "panel_id", name="uq_panel_version_id_panel"),
        {"comment": "只追加的单格生成历史；状态变化由 generation_job 承担"},
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project.id"), index=True, comment="补充隔离列，历史版本必须按项目访问"
    )
    panel_id: Mapped[int] = mapped_column(
        Integer, index=True, comment="所属单格，受项目复合外键保护"
    )
    asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("asset.id"), index=True, comment="成功图像的资产引用，失败记录可为空"
    )
    model: Mapped[str] = mapped_column(String(255), comment="实际执行模型，供追溯使用")
    prompt: Mapped[str] = mapped_column(Text, comment="实际提示词快照，不含服务密钥")
    reference_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("asset.id"), index=True, comment="当次参考图快照，避免角色修改覆盖历史"
    )
    status: Mapped[str] = mapped_column(String(32), comment="追加记录时的结果状态，此后不再更新")
    error: Mapped[str | None] = mapped_column(Text, comment="生成失败原因，未来写入前须脱敏")

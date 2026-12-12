"""角色外观锚点与参考资产一起保存，供后续一致性提示使用。"""

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.common import CreatedAtMixin, IdentityMixin


class Character(IdentityMixin, CreatedAtMixin, Base):
    __tablename__ = "character"
    __table_args__ = {"comment": "项目内的角色圣经；参考图通过资产外键复用"}

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project.id"), index=True, comment="通过已鉴权项目限定角色查询范围"
    )
    approved: Mapped[bool] = mapped_column(default=False, server_default="0")
    name: Mapped[str] = mapped_column(String(100), comment="角色名称")
    appearance_anchor: Mapped[str] = mapped_column(Text, comment="稳定外观描述，独立于当次提示词")
    reference_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("asset.id"), index=True, comment="可选参考图；未来写入前须校验资产所有者"
    )

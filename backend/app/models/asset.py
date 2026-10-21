"""资产与生成记录分离，避免图片路径散落各表。"""

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.common import CreatedAtMixin, IdentityMixin


class Asset(IdentityMixin, CreatedAtMixin, Base):
    __tablename__ = "asset"
    __table_args__ = (
        CheckConstraint("kind IN ('reference', 'panel', 'page_render')", name="kind_allowed"),
        CheckConstraint("width > 0 AND height > 0", name="dimensions_positive"),
        CheckConstraint("bytes >= 0", name="bytes_nonnegative"),
        {"comment": "统一存放参考图、单格图与合成图的文件元数据"},
    )

    owner_id: Mapped[int] = mapped_column(
        ForeignKey("user.id"), index=True, comment="资产必须先按所有者过滤再访问"
    )
    kind: Mapped[str] = mapped_column(String(32), comment="区分参考图、单格图与页面成图")
    storage_path: Mapped[str] = mapped_column(String(1024), comment="受控素材目录内的存储路径")
    mime: Mapped[str] = mapped_column(String(100), comment="文件真实媒体类型")
    width: Mapped[int] = mapped_column(Integer, comment="原图宽度，供后续裁切排版")
    height: Mapped[int] = mapped_column(Integer, comment="原图高度，供后续裁切排版")
    sha256: Mapped[str] = mapped_column(String(64), comment="内容摘要，用于完整性检查")
    bytes: Mapped[int] = mapped_column(Integer, comment="文件大小，供存储与上传限制使用")

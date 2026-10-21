"""所有业务表共用主键与创建时间，便于稳定引用和历史排序。"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, func
from sqlalchemy.orm import Mapped, mapped_column


class IdentityMixin:
    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="稳定主键，供外键引用")


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.current_timestamp(),
        nullable=False,
        comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
    )

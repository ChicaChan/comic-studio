"""用户是所有权与配额的根；这里只声明结构，不实现登录。"""

from sqlalchemy import Boolean, CheckConstraint, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import DEFAULT_DAILY_QUOTA
from app.core.db import Base
from app.models.common import CreatedAtMixin, IdentityMixin


class User(IdentityMixin, CreatedAtMixin, Base):
    __tablename__ = "user"
    __table_args__ = (
        CheckConstraint("daily_quota >= 0", name="daily_quota_nonnegative"),
        {"comment": "用户身份、账号停用与每日配额的归属根"},
    )

    email: Mapped[str] = mapped_column(String(320), unique=True, comment="唯一登录标识")
    password_hash: Mapped[str] = mapped_column(String(255), comment="只存散列，不存原始密码")
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("1"), comment="允许停用账号而保留历史"
    )
    daily_quota: Mapped[int] = mapped_column(
        Integer,
        default=DEFAULT_DAILY_QUOTA,
        server_default=text(str(DEFAULT_DAILY_QUOTA)),
        comment="每日额度；新用户使用配置默认值",
    )

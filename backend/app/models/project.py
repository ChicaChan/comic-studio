"""项目是工作内容的隔离边界，必须先按 owner_id 验证归属。"""

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.common import CreatedAtMixin, IdentityMixin


class Project(IdentityMixin, CreatedAtMixin, Base):
    __tablename__ = "project"
    __table_args__ = {"comment": "以所有者隔离的漫画项目及其创作元数据"}

    owner_id: Mapped[int] = mapped_column(
        ForeignKey("user.id"), index=True, comment="项目所有者，所有项目访问的鉴权入口"
    )
    title: Mapped[str] = mapped_column(String(255), comment="项目名称")
    genre: Mapped[str] = mapped_column(String(100), comment="题材，供未来分镜提示使用")
    style: Mapped[str] = mapped_column(String(255), comment="画风锚点，不保存服务密钥")
    language: Mapped[str] = mapped_column(
        String(32), default="zh-CN", server_default="zh-CN", comment="排版与台词的目标语言"
    )

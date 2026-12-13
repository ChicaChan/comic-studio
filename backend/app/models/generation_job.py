"""任务真源驻留数据库；本阶段只建表，不取任务或执行恢复。"""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.common import CreatedAtMixin, IdentityMixin


class GenerationJob(IdentityMixin, CreatedAtMixin, Base):
    __tablename__ = "generation_job"
    __table_args__ = (
        ForeignKeyConstraint(
            ["panel_id", "project_id"],
            ["panel.id", "panel.project_id"],
            name="fk_generation_job_panel_scope",
        ),
        Index("ix_generation_job_idempotency_key", "idempotency_key", unique=True),
        Index("ix_generation_job_status_created_at", "status", "created_at"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')", name="status_allowed"
        ),
        CheckConstraint("attempts >= 0", name="attempts_nonnegative"),
        {"comment": "持久任务状态、幂等提交与错误记录；不依赖内存队列"},
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project.id"), index=True, comment="任务访问必须先验证项目归属"
    )
    panel_id: Mapped[int] = mapped_column(
        Integer, index=True, comment="单格任务与项目通过复合外键一致"
    )
    kind: Mapped[str] = mapped_column(String(32), comment="任务类型，预留执行器分派入口")
    status: Mapped[str] = mapped_column(
        String(32), default="queued", server_default="queued", comment="持久化排队与执行状态"
    )
    attempts: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), comment="实际尝试次数，后续执行器用于有限重试"
    )
    idempotency_key: Mapped[str] = mapped_column(
        String(255), comment="全局唯一提交键，防止重复创建任务"
    )
    model: Mapped[str] = mapped_column(String(255), comment="入队时固定的模型")
    prompt: Mapped[str] = mapped_column(Text, comment="入队时固定的提示词快照")
    reference_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("asset.id"), index=True, comment="入队时固定的参考图资产"
    )
    candidate_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("asset.id"), comment="样片任务输出，仅明确批准后才能成为参考图"
    )
    error: Mapped[str | None] = mapped_column(Text, comment="最终错误信息，未来写入前须脱敏")
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="实际开始时间，供未来恢复与耗时分析使用"
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="实际结束时间，不代表已有执行逻辑"
    )

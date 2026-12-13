"""Persist generated reference samples without selecting them as story art."""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    # SQLite can add a nullable inline REFERENCES column without rebuilding the jobs table.
    op.execute(
        "ALTER TABLE generation_job ADD COLUMN candidate_asset_id INTEGER REFERENCES asset(id)"
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT count(*) FROM generation_job WHERE kind='reference-sample'")
    ):
        raise RuntimeError("已有主参考样片任务，不能直接降级，请先备份并迁移作品。")
    op.drop_column("generation_job", "candidate_asset_id")

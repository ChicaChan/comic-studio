"""Store the cited event and active reading order without rewriting old panels."""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("project", sa.Column("source_event", sa.JSON(), nullable=True))
    op.add_column("project", sa.Column("shot_order", sa.JSON(), nullable=True))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM project WHERE format='event_story'")):
        raise RuntimeError("已有事件故事，降级会丢失来源和镜头顺序，请先备份迁移作品。")
    op.drop_column("project", "shot_order")
    op.drop_column("project", "source_event")

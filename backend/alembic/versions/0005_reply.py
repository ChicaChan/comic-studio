"""为旧分镜补充空白的第二句对白。"""

import sqlalchemy as sa

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("panel", sa.Column("reply", sa.Text(), nullable=False, server_default=""))


def downgrade():
    op.drop_column("panel", "reply")

"""保存创作灵感并标记历史作品的四格格式。"""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project", sa.Column("idea", sa.Text(), nullable=False, server_default=""))
    op.add_column(
        "project", sa.Column("format", sa.String(32), nullable=False, server_default="four_panel")
    )


def downgrade() -> None:
    op.drop_column("project", "format")
    op.drop_column("project", "idea")

"""角色参考必须先经作者批准，每篇仅一张主参考。"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "character", sa.Column("approved", sa.Boolean(), nullable=False, server_default="0")
    )
    op.create_index(
        "uq_active_reference",
        "character",
        ["project_id"],
        unique=True,
        sqlite_where=sa.text("approved=1"),
    )


def downgrade():
    op.drop_index("uq_active_reference", table_name="character")
    op.drop_column("character", "approved")

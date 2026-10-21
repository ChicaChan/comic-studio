"""将新插入用户的每日额度默认值设为 20。

迁移标识：0002
前置迁移：0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """只改变新插入行的默认值，不更新已有用户额度。"""
    with op.batch_alter_table("user", schema=None) as batch_op:
        batch_op.alter_column("daily_quota", server_default="20")


def downgrade() -> None:
    """回滚时恢复旧默认值，同样不修改已有用户数据。"""
    with op.batch_alter_table("user", schema=None) as batch_op:
        batch_op.alter_column("daily_quota", server_default="0")

"""初始化工程骨架数据表

迁移标识：0001
前置迁移：
生成时间：2026-10-21 08:41:20.488301
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """升级数据库结构。"""
    # 以下表结构由 Alembic 从模型自动生成并经人工检查。
    op.create_table(
        "user",
        sa.Column("email", sa.String(length=320), nullable=False, comment="唯一登录标识"),
        sa.Column(
            "password_hash", sa.String(length=255), nullable=False, comment="只存散列，不存原始密码"
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("1"),
            nullable=False,
            comment="允许停用账号而保留历史",
        ),
        sa.Column(
            "daily_quota",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
            comment="每日额度；后续显式分配额度后使用",
        ),
        sa.Column("id", sa.Integer(), nullable=False, comment="稳定主键，供外键引用"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
            comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
        ),
        sa.CheckConstraint("daily_quota >= 0", name=op.f("ck_user_daily_quota_nonnegative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user")),
        sa.UniqueConstraint("email", name=op.f("uq_user_email")),
        comment="用户身份、账号停用与每日配额的归属根",
    )
    op.create_table(
        "asset",
        sa.Column("owner_id", sa.Integer(), nullable=False, comment="资产必须先按所有者过滤再访问"),
        sa.Column(
            "kind", sa.String(length=32), nullable=False, comment="区分参考图、单格图与页面成图"
        ),
        sa.Column(
            "storage_path",
            sa.String(length=1024),
            nullable=False,
            comment="受控素材目录内的存储路径",
        ),
        sa.Column("mime", sa.String(length=100), nullable=False, comment="文件真实媒体类型"),
        sa.Column("width", sa.Integer(), nullable=False, comment="原图宽度，供后续裁切排版"),
        sa.Column("height", sa.Integer(), nullable=False, comment="原图高度，供后续裁切排版"),
        sa.Column(
            "sha256", sa.String(length=64), nullable=False, comment="内容摘要，用于完整性检查"
        ),
        sa.Column("bytes", sa.Integer(), nullable=False, comment="文件大小，供存储与上传限制使用"),
        sa.Column("id", sa.Integer(), nullable=False, comment="稳定主键，供外键引用"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
            comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
        ),
        sa.CheckConstraint(
            "kind IN ('reference', 'panel', 'page_render')", name=op.f("ck_asset_kind_allowed")
        ),
        sa.CheckConstraint("bytes >= 0", name=op.f("ck_asset_bytes_nonnegative")),
        sa.CheckConstraint("width > 0 AND height > 0", name=op.f("ck_asset_dimensions_positive")),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], name=op.f("fk_asset_owner_id_user")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asset")),
        comment="统一存放参考图、单格图与合成图的文件元数据",
    )
    with op.batch_alter_table("asset", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_asset_owner_id"), ["owner_id"], unique=False)

    op.create_table(
        "project",
        sa.Column(
            "owner_id", sa.Integer(), nullable=False, comment="项目所有者，所有项目访问的鉴权入口"
        ),
        sa.Column("title", sa.String(length=255), nullable=False, comment="项目名称"),
        sa.Column(
            "genre", sa.String(length=100), nullable=False, comment="题材，供未来分镜提示使用"
        ),
        sa.Column(
            "style", sa.String(length=255), nullable=False, comment="画风锚点，不保存服务密钥"
        ),
        sa.Column(
            "language",
            sa.String(length=32),
            server_default="zh-CN",
            nullable=False,
            comment="排版与台词的目标语言",
        ),
        sa.Column("id", sa.Integer(), nullable=False, comment="稳定主键，供外键引用"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
            comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], name=op.f("fk_project_owner_id_user")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project")),
        comment="以所有者隔离的漫画项目及其创作元数据",
    )
    with op.batch_alter_table("project", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_project_owner_id"), ["owner_id"], unique=False)

    op.create_table(
        "character",
        sa.Column(
            "project_id", sa.Integer(), nullable=False, comment="通过已鉴权项目限定角色查询范围"
        ),
        sa.Column("name", sa.String(length=100), nullable=False, comment="角色名称"),
        sa.Column(
            "appearance_anchor", sa.Text(), nullable=False, comment="稳定外观描述，独立于当次提示词"
        ),
        sa.Column(
            "reference_asset_id",
            sa.Integer(),
            nullable=True,
            comment="可选参考图；未来写入前须校验资产所有者",
        ),
        sa.Column("id", sa.Integer(), nullable=False, comment="稳定主键，供外键引用"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
            comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_character_project_id_project")
        ),
        sa.ForeignKeyConstraint(
            ["reference_asset_id"], ["asset.id"], name=op.f("fk_character_reference_asset_id_asset")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_character")),
        comment="项目内的角色圣经；参考图通过资产外键复用",
    )
    with op.batch_alter_table("character", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_character_project_id"), ["project_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_character_reference_asset_id"), ["reference_asset_id"], unique=False
        )

    op.create_table(
        "page",
        sa.Column(
            "project_id", sa.Integer(), nullable=False, comment="页面查询始终限定在已鉴权项目内"
        ),
        sa.Column("index", sa.Integer(), nullable=False, comment="从零开始的项目内页序，不能重复"),
        sa.Column(
            "layout",
            sa.String(length=16),
            server_default="2x2",
            nullable=False,
            comment="固定布局，防止越界扩展任意版式",
        ),
        sa.Column("id", sa.Integer(), nullable=False, comment="稳定主键，供外键引用"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
            comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
        ),
        sa.CheckConstraint("layout = '2x2'", name=op.f("ck_page_layout_fixed_2x2")),
        sa.CheckConstraint('"index" >= 0', name=op.f("ck_page_index_nonnegative")),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_page_project_id_project")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_page")),
        sa.UniqueConstraint("id", "project_id", name="uq_page_id_project"),
        sa.UniqueConstraint("project_id", "index", name="uq_page_project_index"),
        comment="项目内有序页面；P0 的版式严格限定为 2×2",
    )
    with op.batch_alter_table("page", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_page_project_id"), ["project_id"], unique=False)

    op.create_table(
        "page_render",
        sa.Column(
            "project_id", sa.Integer(), nullable=False, comment="补充隔离列，成图历史按项目查询"
        ),
        sa.Column(
            "page_id", sa.Integer(), nullable=False, comment="所属页面，复合外键保持项目一致"
        ),
        sa.Column(
            "asset_id", sa.Integer(), nullable=False, comment="最终成图资产，不重复存储文件内容"
        ),
        sa.Column(
            "layout_params",
            sa.JSON(),
            nullable=False,
            comment="合成当时的布局与台词参数快照，用于复现",
        ),
        sa.Column("id", sa.Integer(), nullable=False, comment="稳定主键，供外键引用"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
            comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["asset.id"], name=op.f("fk_page_render_asset_id_asset")
        ),
        sa.ForeignKeyConstraint(
            ["page_id", "project_id"],
            ["page.id", "page.project_id"],
            name="fk_page_render_page_scope",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_page_render_project_id_project")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_page_render")),
        comment="页面合成输出与当时的排版参数快照",
    )
    with op.batch_alter_table("page_render", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_page_render_asset_id"), ["asset_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_page_render_page_id"), ["page_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_page_render_project_id"), ["project_id"], unique=False)

    op.create_table(
        "panel",
        sa.Column(
            "project_id", sa.Integer(), nullable=False, comment="补充隔离列，单格查询不依赖裸 ID"
        ),
        sa.Column("page_id", sa.Integer(), nullable=False, comment="复合外键保证页面属于同项目"),
        sa.Column("index", sa.Integer(), nullable=False, comment="从零开始的格序，限制为四个位置"),
        sa.Column("scene", sa.Text(), nullable=False, comment="场景描述"),
        sa.Column("action", sa.Text(), nullable=False, comment="动作描述"),
        sa.Column("expression", sa.Text(), nullable=False, comment="表情描述"),
        sa.Column("shot", sa.String(length=100), nullable=False, comment="镜头描述"),
        sa.Column("dialogue", sa.Text(), nullable=False, comment="独立台词，未来由排版引擎叠加"),
        sa.Column(
            "current_version_id",
            sa.Integer(),
            nullable=True,
            comment="只允许指向本格历史，切换指针即可回滚",
        ),
        sa.Column("id", sa.Integer(), nullable=False, comment="稳定主键，供外键引用"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
            comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
        ),
        sa.CheckConstraint('"index" BETWEEN 0 AND 3', name=op.f("ck_panel_index_four_panels")),
        sa.ForeignKeyConstraint(
            ["current_version_id", "id"],
            ["panel_version.id", "panel_version.panel_id"],
            name="fk_panel_current_version_own_panel",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["page_id", "project_id"], ["page.id", "page.project_id"], name="fk_panel_page_scope"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_panel_project_id_project")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_panel")),
        sa.UniqueConstraint("id", "project_id", name="uq_panel_id_project"),
        sa.UniqueConstraint("page_id", "index", name="uq_panel_page_index"),
        comment="一格的结构化分镜、可编辑台词和可回滚的当前版本指针",
    )
    with op.batch_alter_table("panel", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_panel_current_version_id"), ["current_version_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_panel_page_id"), ["page_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_panel_project_id"), ["project_id"], unique=False)

    op.create_table(
        "generation_job",
        sa.Column("project_id", sa.Integer(), nullable=False, comment="任务访问必须先验证项目归属"),
        sa.Column(
            "panel_id", sa.Integer(), nullable=False, comment="单格任务与项目通过复合外键一致"
        ),
        sa.Column(
            "kind", sa.String(length=32), nullable=False, comment="任务类型，预留执行器分派入口"
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="queued",
            nullable=False,
            comment="持久化排队与执行状态",
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
            comment="实际尝试次数，后续执行器用于有限重试",
        ),
        sa.Column(
            "idempotency_key",
            sa.String(length=255),
            nullable=False,
            comment="全局唯一提交键，防止重复创建任务",
        ),
        sa.Column("model", sa.String(length=255), nullable=False, comment="入队时固定的模型"),
        sa.Column("prompt", sa.Text(), nullable=False, comment="入队时固定的提示词快照"),
        sa.Column(
            "reference_asset_id", sa.Integer(), nullable=True, comment="入队时固定的参考图资产"
        ),
        sa.Column("error", sa.Text(), nullable=True, comment="最终错误信息，未来写入前须脱敏"),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="实际开始时间，供未来恢复与耗时分析使用",
        ),
        sa.Column(
            "finished_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="实际结束时间，不代表已有执行逻辑",
        ),
        sa.Column("id", sa.Integer(), nullable=False, comment="稳定主键，供外键引用"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
            comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name=op.f("ck_generation_job_status_allowed"),
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_generation_job_attempts_nonnegative")),
        sa.ForeignKeyConstraint(
            ["panel_id", "project_id"],
            ["panel.id", "panel.project_id"],
            name="fk_generation_job_panel_scope",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_generation_job_project_id_project")
        ),
        sa.ForeignKeyConstraint(
            ["reference_asset_id"],
            ["asset.id"],
            name=op.f("fk_generation_job_reference_asset_id_asset"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_generation_job")),
        comment="持久任务状态、幂等提交与错误记录；不依赖内存队列",
    )
    with op.batch_alter_table("generation_job", schema=None) as batch_op:
        batch_op.create_index("ix_generation_job_idempotency_key", ["idempotency_key"], unique=True)
        batch_op.create_index(batch_op.f("ix_generation_job_panel_id"), ["panel_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_generation_job_project_id"), ["project_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_generation_job_reference_asset_id"), ["reference_asset_id"], unique=False
        )
        batch_op.create_index(
            "ix_generation_job_status_created_at", ["status", "created_at"], unique=False
        )

    op.create_table(
        "panel_version",
        sa.Column(
            "project_id", sa.Integer(), nullable=False, comment="补充隔离列，历史版本必须按项目访问"
        ),
        sa.Column("panel_id", sa.Integer(), nullable=False, comment="所属单格，受项目复合外键保护"),
        sa.Column(
            "asset_id", sa.Integer(), nullable=True, comment="成功图像的资产引用，失败记录可为空"
        ),
        sa.Column(
            "model", sa.String(length=255), nullable=False, comment="实际执行模型，供追溯使用"
        ),
        sa.Column("prompt", sa.Text(), nullable=False, comment="实际提示词快照，不含服务密钥"),
        sa.Column(
            "reference_asset_id",
            sa.Integer(),
            nullable=True,
            comment="当次参考图快照，避免角色修改覆盖历史",
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            comment="追加记录时的结果状态，此后不再更新",
        ),
        sa.Column("error", sa.Text(), nullable=True, comment="生成失败原因，未来写入前须脱敏"),
        sa.Column("id", sa.Integer(), nullable=False, comment="稳定主键，供外键引用"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
            comment="按 UTC 记录创建时间，支持任务排队与历史追溯",
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["asset.id"], name=op.f("fk_panel_version_asset_id_asset")
        ),
        sa.ForeignKeyConstraint(
            ["panel_id", "project_id"],
            ["panel.id", "panel.project_id"],
            name="fk_panel_version_panel_scope",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_panel_version_project_id_project")
        ),
        sa.ForeignKeyConstraint(
            ["reference_asset_id"],
            ["asset.id"],
            name=op.f("fk_panel_version_reference_asset_id_asset"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_panel_version")),
        sa.UniqueConstraint("id", "panel_id", name="uq_panel_version_id_panel"),
        comment="只追加的单格生成历史；状态变化由 generation_job 承担",
    )
    with op.batch_alter_table("panel_version", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_panel_version_asset_id"), ["asset_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_panel_version_panel_id"), ["panel_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_panel_version_project_id"), ["project_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_panel_version_reference_asset_id"), ["reference_asset_id"], unique=False
        )

    # 在数据库层保护历史，直接 SQL 与 ORM 批量写入均不能绕过。
    op.execute("""
        CREATE TRIGGER panel_version_no_update
        BEFORE UPDATE ON panel_version
        BEGIN
            SELECT RAISE(ABORT, '单格版本历史不可修改');
        END
    """)
    op.execute("""
        CREATE TRIGGER panel_version_no_delete
        BEFORE DELETE ON panel_version
        BEGIN
            SELECT RAISE(ABORT, '单格版本历史不可删除');
        END
    """)
    op.execute("""
        CREATE TRIGGER panel_version_no_replace
        BEFORE INSERT ON panel_version
        WHEN EXISTS (SELECT 1 FROM panel_version WHERE id = NEW.id)
        BEGIN
            SELECT RAISE(ABORT, '单格版本历史不可覆盖');
        END
    """)

    # 自动生成的表结构结束。


def downgrade() -> None:
    """回退数据库结构，必要时清理不可变保护触发器。"""
    # 以下表结构由 Alembic 从模型自动生成并经人工检查。
    # 整体回退会销毁历史；先移除保护，再解除循环引用。
    op.execute("DROP TRIGGER IF EXISTS panel_version_no_replace")
    op.execute("DROP TRIGGER IF EXISTS panel_version_no_delete")
    op.execute("DROP TRIGGER IF EXISTS panel_version_no_update")
    op.execute("UPDATE panel SET current_version_id = NULL")
    with op.batch_alter_table("panel_version", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_panel_version_reference_asset_id"))
        batch_op.drop_index(batch_op.f("ix_panel_version_project_id"))
        batch_op.drop_index(batch_op.f("ix_panel_version_panel_id"))
        batch_op.drop_index(batch_op.f("ix_panel_version_asset_id"))

    op.drop_table("panel_version")
    with op.batch_alter_table("generation_job", schema=None) as batch_op:
        batch_op.drop_index("ix_generation_job_status_created_at")
        batch_op.drop_index(batch_op.f("ix_generation_job_reference_asset_id"))
        batch_op.drop_index(batch_op.f("ix_generation_job_project_id"))
        batch_op.drop_index(batch_op.f("ix_generation_job_panel_id"))
        batch_op.drop_index("ix_generation_job_idempotency_key")

    op.drop_table("generation_job")
    with op.batch_alter_table("panel", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_panel_project_id"))
        batch_op.drop_index(batch_op.f("ix_panel_page_id"))
        batch_op.drop_index(batch_op.f("ix_panel_current_version_id"))

    op.drop_table("panel")
    with op.batch_alter_table("page_render", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_page_render_project_id"))
        batch_op.drop_index(batch_op.f("ix_page_render_page_id"))
        batch_op.drop_index(batch_op.f("ix_page_render_asset_id"))

    op.drop_table("page_render")
    with op.batch_alter_table("page", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_page_project_id"))

    op.drop_table("page")
    with op.batch_alter_table("character", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_character_reference_asset_id"))
        batch_op.drop_index(batch_op.f("ix_character_project_id"))

    op.drop_table("character")
    with op.batch_alter_table("project", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_project_owner_id"))

    op.drop_table("project")
    with op.batch_alter_table("asset", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_asset_owner_id"))

    op.drop_table("asset")
    op.drop_table("user")
    # 自动生成的表结构结束。

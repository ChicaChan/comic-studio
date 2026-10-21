"""使用应用一致的异步 SQLite 连接与完整模型 metadata 执行迁移。"""

import asyncio
from logging.config import fileConfig

from sqlalchemy.engine import Connection

from alembic import context
from app import models  # noqa: F401 通过导入注册全部模型
from app.core.config import settings
from app.core.db import Base, make_engine

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """不连接数据库，输出 SQLite 迁移 SQL。"""
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """异步驱动通过 run_sync 交给 Alembic 的同步 DDL 接口。"""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()
        # 批量重建表期间暂停外键检查，提交前仍须核对全部引用完整性。
        if connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("迁移后外键完整性检查失败")


async def run_async_migrations() -> None:
    """每次迁移后释放连接，不在应用启动时自动 create_all。"""
    connectable = make_engine(settings.database_url)
    try:
        async with connectable.connect() as connection:
            # SQLite 修改列默认值必须重建表；被引用的用户表需要在事务外暂停外键检查。
            await connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            await connection.commit()
            try:
                await connection.run_sync(do_run_migrations)
                await connection.commit()
            finally:
                await connection.rollback()
                await connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                await connection.commit()
    finally:
        await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())

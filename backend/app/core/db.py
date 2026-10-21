"""异步 SQLite 基础设施；迁移是创建表结构的唯一入口。"""

from pathlib import Path

from sqlalchemy import MetaData, event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """统一命名约束，保证 Alembic 能稳定识别结构变化。"""

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


def make_engine(database_url: str) -> AsyncEngine:
    """每个连接都开启外键、WAL 和锁等待，供 API 与迁移共同使用。"""
    url = make_url(database_url)
    if url.drivername != "sqlite+aiosqlite":
        raise ValueError("Phase 0 仅支持 sqlite+aiosqlite")
    if url.database and url.database != ":memory:":
        Path(url.database).expanduser().parent.mkdir(parents=True, exist_ok=True)
    async_engine = create_async_engine(database_url, echo=False)

    @event.listens_for(async_engine.sync_engine, "connect")
    def configure_sqlite(connection, _record) -> None:
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
        finally:
            cursor.close()

    return async_engine


engine = make_engine(settings.database_url)
session_factory = async_sessionmaker(engine, expire_on_commit=False)

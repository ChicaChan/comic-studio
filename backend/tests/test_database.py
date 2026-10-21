"""验证迁移后的真实数据库约束，而非只检查模型声明。"""

import sqlite3

import pytest
from sqlalchemy import text

from app.core.db import make_engine


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE panel_version SET prompt = '改写' WHERE id = 1",
        "DELETE FROM panel_version WHERE id = 1",
        "INSERT OR REPLACE INTO panel_version "
        "(id, project_id, panel_id, model, prompt, status) "
        "VALUES (1, 1, 1, '替换', '覆盖', 'failed')",
    ],
)
def test_version_history_rejects_mutation(database, statement):
    """直接 SQL 也不能更新、删除或借 REPLACE 覆盖历史。"""
    with pytest.raises(sqlite3.IntegrityError, match="历史不可"):
        database.execute(statement)
    assert database.execute("SELECT prompt FROM panel_version WHERE id = 1").fetchone() == (
        "画面留白",
    )


def test_current_pointer_can_roll_back_but_cannot_cross_panel(database):
    """同格切换合法，别格版本被循环复合外键拒绝。"""
    for version in (1, 2, 1):
        database.execute("UPDATE panel SET current_version_id = ? WHERE id = 1", (version,))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute("UPDATE panel SET current_version_id = 3 WHERE id = 1")
    assert database.execute("SELECT current_version_id FROM panel WHERE id = 1").fetchone() == (1,)


def test_child_references_cannot_cross_project(database):
    """项目隔离列必须与页面、单格归属保持一致。"""
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute("UPDATE panel SET page_id = 2 WHERE id = 2")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute(
            "INSERT INTO generation_job "
            "(project_id, panel_id, kind, idempotency_key, model, prompt) "
            "VALUES (1, 3, 'panel', '跨项目', '模型占位', '画面')"
        )
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute(
            "INSERT INTO panel_version (project_id, panel_id, model, prompt, status) "
            "VALUES (1, 3, '模型占位', '画面', 'failed')"
        )


def test_job_idempotency_and_queue_index(database):
    """幂等键由数据库唯一索引保护，排队索引列序匹配 worker 查询。"""
    statement = (
        "INSERT INTO generation_job "
        "(project_id, panel_id, kind, idempotency_key, model, prompt) "
        "VALUES (1, 1, 'panel', '同一提交', '模型占位', '画面')"
    )
    database.execute(statement)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        database.execute(statement)
    indexes = {row[1]: row[2] for row in database.execute("PRAGMA index_list(generation_job)")}
    assert indexes["ix_generation_job_idempotency_key"] == 1
    assert [
        row[2] for row in database.execute("PRAGMA index_info(ix_generation_job_status_created_at)")
    ] == ["status", "created_at"]
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        database.execute("UPDATE generation_job SET status = 'unknown'")


def test_fixed_layout_and_unique_panel_positions(database):
    """数据库禁止非 2×2 布局、超出四格的位置和重复格序。"""
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        database.execute("UPDATE page SET layout = '3x3' WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        database.execute('UPDATE panel SET "index" = 4 WHERE id = 2')
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        database.execute('UPDATE panel SET "index" = 0 WHERE id = 2')
    assert database.execute("PRAGMA foreign_key_check").fetchall() == []


async def test_async_connections_enable_wal_and_foreign_keys(migrated_database):
    """验证真实异步连接已开启 WAL、外键及忙等待。"""
    engine = make_engine(f"sqlite+aiosqlite:///{migrated_database}")
    try:
        async with engine.connect() as connection:
            assert (await connection.execute(text("PRAGMA journal_mode"))).scalar_one() == "wal"
            assert (await connection.execute(text("PRAGMA foreign_keys"))).scalar_one() == 1
            assert (await connection.execute(text("PRAGMA busy_timeout"))).scalar_one() == 5000
    finally:
        await engine.dispose()

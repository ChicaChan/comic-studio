"""测试只使用临时 SQLite 文件，不污染默认数据库或调用模型。"""

import os
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

# 所有测试默认禁用真实模型 provider；依赖安装也由执行命令的离线模式约束。
os.environ["TEXT_PROVIDER"] = "mock"
os.environ["IMAGE_PROVIDER"] = "mock"

BACKEND_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def forbid_external_network(monkeypatch):
    """阻断真实 HTTP 传输、DNS 和套接字连接，ASGI 与 MockTransport 不受影响。"""
    import httpx

    def blocked(*_args, **_kwargs):
        raise AssertionError("测试禁止任何外部网络调用")

    async def async_blocked(*_args, **_kwargs):
        blocked()

    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", async_blocked)


@pytest.fixture(scope="module")
def migrated_database(tmp_path_factory) -> Path:
    """从空文件执行真实迁移，避免 create_all 掩盖迁移缺失。"""
    database = tmp_path_factory.mktemp("sqlite") / "test.db"
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_ROOT,
        env={**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{database}"},
        check=True,
        capture_output=True,
        text=True,
    )
    return database


@pytest.fixture
def database(migrated_database):
    """两用户、两项目及各自单格，便于验证结构上的隔离约束。"""
    connection = sqlite3.connect(migrated_database)
    connection.execute("PRAGMA foreign_keys=ON")
    connection.executemany(
        'INSERT INTO "user" (id, email, password_hash) VALUES (?, ?, ?)',
        [(1, "a@example.test", "散列占位"), (2, "b@example.test", "散列占位")],
    )
    connection.executemany(
        "INSERT INTO project (id, owner_id, title, genre, style) VALUES (?, ?, ?, ?, ?)",
        [(1, 1, "甲", "日常", "简笔"), (2, 2, "乙", "日常", "简笔")],
    )
    connection.executemany(
        'INSERT INTO page (id, project_id, "index") VALUES (?, ?, 0)', [(1, 1), (2, 2)]
    )
    connection.executemany(
        'INSERT INTO panel (id, project_id, page_id, "index", '
        "scene, action, expression, shot, dialogue)"
        " VALUES (?, ?, ?, ?, '室内', '站立', '微笑', '中景', '你好')",
        [(1, 1, 1, 0), (2, 1, 1, 1), (3, 2, 2, 0)],
    )
    connection.executemany(
        "INSERT INTO panel_version (id, project_id, panel_id, model, prompt, status) "
        "VALUES (?, ?, ?, '模型占位', '画面留白', 'failed')",
        [(1, 1, 1), (2, 1, 1), (3, 2, 3)],
    )
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()

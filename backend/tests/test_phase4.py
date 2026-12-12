"""通过临时数据库、真实 PNG 与假模型验证三个端到端问题的回归。"""

import hashlib
import io
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import func, select
from test_phase1_api import account, create_character, create_project
from test_phase1_api import api as api
from test_phase1_api import owned as owned

from app.core.config import DEFAULT_DAILY_QUOTA, Settings, settings
from app.core.storage import store_png
from app.engine import export
from app.models import Asset, GenerationJob, Panel, PanelVersion, User
from app.providers.fake_image import FakeImageProvider
from app.providers.prompt_constraints import (
    IMAGE_PROMPT_HARD_CONSTRAINT,
    PANEL_COMPOSITION_GUIDANCE,
)
from app.worker.main import GenerationWorker

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def png_bytes(size=(13, 9)) -> bytes:
    """本地生成已知尺寸的 PNG，不接触任何模型服务。"""
    output = io.BytesIO()
    Image.new("RGB", size, (17, 83, 129)).save(output, format="PNG")
    return output.getvalue()


@pytest.mark.parametrize("configured_quota", [None, 7, 0])
async def test_registered_quota_comes_from_environment_and_controls_generation(
    api, monkeypatch, configured_quota
):
    """注册后直接生成；零额度来自配置，不通过更新数据库伪造。"""
    client, _provider, factory = api
    monkeypatch.delenv("DEFAULT_DAILY_QUOTA", raising=False)
    if configured_quota is not None:
        monkeypatch.setenv("DEFAULT_DAILY_QUOTA", str(configured_quota))
    config = Settings(_env_file=None)
    expected_quota = DEFAULT_DAILY_QUOTA if configured_quota is None else configured_quota
    assert config.default_daily_quota == expected_quota
    if configured_quota is None:
        assert expected_quota == 20 and expected_quota > 0
    monkeypatch.setattr(settings, "default_daily_quota", config.default_daily_quota)
    headers = await account(client, "quota@example.test")
    async with factory() as db:
        user = await db.scalar(select(User).where(User.email == "quota@example.test"))
        assert user.daily_quota == expected_quota
    project_id = await create_project(client, headers)
    response = await client.post(
        f"/api/projects/{project_id}/generate",
        headers={**headers, "Idempotency-Key": "first-generation"},
    )
    assert response.status_code == (429 if expected_quota == 0 else 200)
    if expected_quota == 0:
        assert response.json()["detail"] == "每日生成额度为 0 个任务，今日已用 0"
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(GenerationJob)) == (
            0 if expected_quota == 0 else 4
        )


def test_negative_default_quota_is_rejected(monkeypatch):
    monkeypatch.setenv("DEFAULT_DAILY_QUOTA", "-1")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


async def test_quota_config_change_preserves_existing_user(api, monkeypatch):
    client, _provider, factory = api
    monkeypatch.setattr(settings, "default_daily_quota", 9)
    await account(client, "existing@example.test")
    monkeypatch.setattr(settings, "default_daily_quota", 0)
    await account(client, "new@example.test")
    async with factory() as db:
        quotas = dict((await db.execute(select(User.email, User.daily_quota))).all())
    assert quotas == {"existing@example.test": 9, "new@example.test": 0}


def test_raw_insert_uses_nonzero_server_default(database):
    """绕过注册和 ORM 时，新插入行仍有默认额度，显式零额度得到保留。"""
    assert database.execute('SELECT daily_quota FROM "user" ORDER BY id').fetchall() == [
        (DEFAULT_DAILY_QUOTA,),
        (DEFAULT_DAILY_QUOTA,),
    ]
    database.execute(
        'INSERT INTO "user" (email, password_hash, daily_quota) VALUES (?, ?, 0)',
        ("explicit-zero@example.test", "散列占位"),
    )
    assert database.execute(
        'SELECT daily_quota FROM "user" WHERE email=?', ("explicit-zero@example.test",)
    ).fetchone() == (0,)


def test_upgrade_and_downgrade_preserve_users_and_references(tmp_path):
    """携带关联数据升级旧库，确认只有列默认值变化，历史额度和外键完整保留。"""
    database = tmp_path / "upgrade.db"

    def migrate(operation, revision):
        subprocess.run(
            [sys.executable, "-m", "alembic", operation, revision],
            cwd=BACKEND_ROOT,
            env={**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{database}"},
            check=True,
            capture_output=True,
            text=True,
        )

    def snapshot(connection):
        tables = ("user", "project", "asset", "page", "panel", "panel_version")
        return {
            name: connection.execute(f'SELECT * FROM "{name}" ORDER BY id').fetchall()
            for name in tables
        }

    migrate("upgrade", "0001")
    with sqlite3.connect(database) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        # 首个用户不指定额度，确认测试起点确为默认值为零的旧结构。
        connection.execute(
            'INSERT INTO "user" (email, password_hash) VALUES (?, ?)',
            ("old-zero@example.test", "散列占位"),
        )
        connection.executemany(
            'INSERT INTO "user" (email, password_hash, daily_quota) VALUES (?, ?, ?)',
            [
                ("old-seven@example.test", "散列占位", 7),
                ("old-thirty@example.test", "散列占位", 30),
            ],
        )
        assert connection.execute('SELECT daily_quota FROM "user" ORDER BY id').fetchall() == [
            (0,),
            (7,),
            (30,),
        ]
        connection.execute(
            "INSERT INTO project (owner_id, title, genre, style) "
            "VALUES (1, '旧项目', '日常', '线稿')"
        )
        connection.execute(
            "INSERT INTO asset (owner_id, kind, storage_path, mime, width, height, sha256, bytes) "
            "VALUES (1, 'panel', '历史.png', 'image/png', 13, 9, '历史摘要', 123)"
        )
        connection.execute('INSERT INTO page (project_id, "index") VALUES (1, 0)')
        connection.execute(
            'INSERT INTO panel (project_id, page_id, "index", '
            "scene, action, expression, shot, dialogue) "
            "VALUES (1, 1, 0, '场景', '动作', '表情', '中景', '台词')"
        )
        connection.execute(
            "INSERT INTO panel_version (project_id, panel_id, asset_id, model, prompt, status) "
            "VALUES (1, 1, 1, 'mock-image', '历史画面', 'succeeded')"
        )
        connection.execute("UPDATE panel SET current_version_id=1 WHERE id=1")
        before = snapshot(connection)
    migrate("upgrade", "0002")
    with sqlite3.connect(database) as connection:
        assert snapshot(connection) == before
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        connection.execute(
            'INSERT INTO "user" (email, password_hash) VALUES (?, ?)',
            ("after-upgrade@example.test", "散列占位"),
        )
        assert connection.execute('SELECT daily_quota FROM "user" WHERE id=4').fetchone() == (20,)
        after_upgrade = snapshot(connection)
    migrate("downgrade", "0001")
    with sqlite3.connect(database) as connection:
        assert snapshot(connection) == after_upgrade
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        connection.execute(
            'INSERT INTO "user" (email, password_hash) VALUES (?, ?)',
            ("after-downgrade@example.test", "散列占位"),
        )
        assert connection.execute('SELECT daily_quota FROM "user" WHERE id=5').fetchone() == (0,)
        with pytest.raises(sqlite3.IntegrityError, match="历史不可"):
            connection.execute("UPDATE panel_version SET prompt='改写' WHERE id=1")


@pytest.mark.parametrize("operation", ["generate", "regenerate", "batch", "reference"])
async def test_image_prompt_constraints_reach_mock_provider(owned, operation):
    """单格、重绘、批量和参考图编辑的实际调用与历史快照都保留硬约束。"""
    client, headers, project_id, _text_provider, factory = owned
    async with factory() as db:
        panel = await db.scalar(select(Panel).where(Panel.project_id == project_id))
        panel.scene = "公园"
        panel.shot = "中景，关注人物"
        panel.dialogue = "这句台词只能由排版层绘制"
        await db.commit()
        panel_id = panel.id
    if operation == "reference":
        character_id = await create_character(client, headers, project_id)
        uploaded = await client.post(
            f"/api/projects/{project_id}/characters/{character_id}/reference",
            headers=headers,
            files={"file": ("reference.png", png_bytes(), "image/png")},
        )
        assert uploaded.status_code == 201
        assert (
            await client.put(
                f"/api/projects/{project_id}/characters/{character_id}/review",
                headers=headers,
                json={"asset_id": uploaded.json()["id"], "approved": True},
            )
        ).status_code == 200
    path = (
        f"/api/projects/{project_id}/generate"
        if operation == "batch"
        else (
            f"/api/projects/{project_id}/panels/{panel_id}/"
            f"{'regenerate' if operation == 'regenerate' else 'generate'}"
        )
    )
    response = await client.post(path, headers={**headers, "Idempotency-Key": operation})
    assert response.status_code == 200
    provider = FakeImageProvider()
    worker = GenerationWorker(factory.kw["bind"], factory, provider)
    while await worker.process_one():
        pass
    assert len(provider.calls) == (4 if operation == "batch" else 1)
    for call in provider.calls:
        prompt = call["prompt"]
        # 硬约束完整保留在画面规格段，末段现在专门禁止实现要求进入故事。
        technical, story = prompt.split("\n\n[剧情内容｜据此绘制画面]\n", 1)
        assert technical == (
            f"[画面规格｜实现要求，不属于故事内容]\n{IMAGE_PROMPT_HARD_CONSTRAINT}\n\n"
            f"[构图要求｜实现要求，不属于故事内容]\n{PANEL_COMPOSITION_GUIDANCE}"
        )
        story, prohibitions = story.split("\n\n[禁止事项]\n", 1)
        assert IMAGE_PROMPT_HARD_CONSTRAINT not in story
        assert PANEL_COMPOSITION_GUIDANCE not in story
        assert "角色不应该讨论气泡、留白、排版或任何制作流程。" in prohibitions
        for keyword in (
            "No speech bubbles",
            "No dialogue boxes",
            "No text",
            "no lettering",
            "no captions",
            "no sound effects",
            "upper area of the panel clean and empty",
        ):
            assert keyword in prompt
        assert "这句台词只能由排版层绘制" not in prompt
        assert call["kind"] == ("edit" if operation == "reference" else "generate")
    async with factory() as db:
        jobs = (await db.scalars(select(GenerationJob).order_by(GenerationJob.id))).all()
        versions = (await db.scalars(select(PanelVersion).order_by(PanelVersion.id))).all()
        assert [job.prompt for job in jobs] == [call["prompt"] for call in provider.calls]
        assert [version.prompt for version in versions] == [job.prompt for job in jobs]
        assert all(job.status == "succeeded" for job in jobs)


def test_skill_documents_exact_image_constraint():
    skill = BACKEND_ROOT / "app/skills/comic-panel-grammar/SKILL.md"
    assert IMAGE_PROMPT_HARD_CONSTRAINT in skill.read_text(encoding="utf-8")


@pytest.mark.parametrize("kind", ["reference", "panel", "page_render"])
async def test_stored_png_metadata_matches_actual_file(owned, kind):
    """真实写入并重新从数据库读取，逐项比较文件长度、摘要和尺寸。"""
    _client, _headers, _project_id, _provider, factory = owned
    data = png_bytes()
    async with factory() as db:
        owner_id = await db.scalar(select(User.id))
        asset = store_png(data, owner_id, kind)
        db.add(asset)
        await db.commit()
        asset_id = asset.id
    async with factory() as db:
        asset = await db.get(Asset, asset_id)
        path = Path(asset.storage_path)
        actual = path.read_bytes()
        assert actual == data
        assert asset.bytes == path.stat().st_size == len(actual) == len(data)
        assert asset.sha256 == hashlib.sha256(actual).hexdigest()
        with Image.open(io.BytesIO(actual)) as image:
            assert image.format == "PNG"
            assert (asset.width, asset.height) == image.size == (13, 9)


async def test_compose_response_database_and_download_metadata_agree(owned, monkeypatch):
    """只模拟渲染边界，完整验证合成、落盘、序列化和下载的同一份 PNG。"""
    client, headers, project_id, _provider, factory = owned
    response = await client.post(
        f"/api/projects/{project_id}/generate",
        headers={**headers, "Idempotency-Key": "compose-metadata"},
    )
    assert response.status_code == 200
    worker = GenerationWorker(factory.kw["bind"], factory, FakeImageProvider())
    while await worker.process_one():
        pass
    data = png_bytes((1600, 1200))
    render = AsyncMock(return_value=data)
    monkeypatch.setattr(export, "render_page", render)
    composed = await client.post(f"/api/projects/{project_id}/compose", headers=headers)
    assert composed.status_code == 200
    render.assert_awaited_once()
    metadata = composed.json()
    downloaded = await client.get(f"/api/assets/{metadata['id']}", headers=headers)
    assert downloaded.status_code == 200
    assert downloaded.content == data
    async with factory() as db:
        asset = await db.get(Asset, metadata["id"])
        path = Path(asset.storage_path)
        assert path.read_bytes() == data
        assert metadata["bytes"] == asset.bytes == path.stat().st_size == len(downloaded.content)
        assert metadata["sha256"] == asset.sha256 == hashlib.sha256(data).hexdigest()
        with Image.open(io.BytesIO(downloaded.content)) as image:
            assert (metadata["width"], metadata["height"]) == image.size == (1600, 1200)
            assert (asset.width, asset.height) == image.size

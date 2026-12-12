"""使用迁移后的临时数据库和假模型验证鉴权、隔离及创作原子性。"""

import hashlib
import io
import json
import sqlite3
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.dependencies import get_db
from app.core.config import settings
from app.core.db import make_engine
from app.core.security import create_access_token, verify_password
from app.main import app
from app.models import Asset, Character, Page, Panel, Project, User
from app.providers import get_text_provider
from app.providers.fake import FakeTextProvider


@pytest.fixture
async def api(tmp_path, migrated_database, monkeypatch):
    """复制真实迁移产物，每项测试独占数据库、文件目录和依赖覆盖。"""
    database_path = tmp_path / "api.db"
    with (
        sqlite3.connect(migrated_database) as source,
        sqlite3.connect(database_path) as destination,
    ):
        source.backup(destination)
    monkeypatch.setattr(settings, "secret_key", SecretStr("phase1-test-secret-key-0123456789"))
    monkeypatch.setattr(settings, "text_provider", "mock")
    monkeypatch.setattr(settings, "asset_directory", tmp_path / "assets")
    engine = make_engine(f"sqlite+aiosqlite:///{database_path}")
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def db_override():
        async with factory() as session:
            yield session

    provider = FakeTextProvider()
    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[get_text_provider] = lambda: provider
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client, provider, factory
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.fixture
async def owned(api):
    client, provider, factory = api
    headers = await account(client, "owner@example.test")
    project_id = await create_project(client, headers)
    return client, headers, project_id, provider, factory


async def account(client, email):
    response = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "password123",
        },
    )
    assert response.status_code == 201
    login = await client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": "password123",
        },
    )
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"
    assert login.json()["expires_in"] == settings.access_token_expire_minutes * 60
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def create_project(client, headers, title="测试项目"):
    response = await client.post(
        "/api/projects",
        headers=headers,
        json={
            "title": title,
            "genre": "日常",
            "style": "线稿",
            "language": "zh-CN",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


async def create_character(client, headers, project_id):
    response = await client.post(
        f"/api/projects/{project_id}/characters",
        headers=headers,
        json={"name": "主角", "appearance_anchor": "红色围巾"},
    )
    assert response.status_code == 201
    return response.json()["id"]


def picture_bytes(image_format="PNG"):
    output = io.BytesIO()
    Image.new("RGB", (8, 6), color="red").save(output, format=image_format)
    return output.getvalue()


async def panel_snapshot(factory, project_id):
    """直接从新会话读取全部持久字段，避免仅依赖接口展示判断没有改写。"""
    async with factory() as session:
        panels = (
            await session.scalars(
                select(Panel).where(Panel.project_id == project_id).order_by(Panel.index)
            )
        ).all()
        return [
            tuple(getattr(panel, column.name) for column in Panel.__table__.columns)
            for panel in panels
        ]


async def test_auth_registration_login_me_and_errors(api):
    client, _provider, factory = api
    headers = await account(client, "one@example.test")
    me = await client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["email"] == "one@example.test"
    assert set(me.json()) == {"id", "email"}
    assert (
        await client.post(
            "/api/auth/login",
            json={
                "email": "one@example.test",
                "password": "incorrect1",
            },
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/auth/login",
            json={
                "email": "absent@example.test",
                "password": "password123",
            },
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/auth/register",
            json={
                "email": "ONE@example.test",
                "password": "password123",
            },
        )
    ).status_code == 409
    async with factory() as session:
        user = await session.get(User, me.json()["id"])
        assert user.password_hash.startswith("$2b$")
        assert verify_password("password123", user.password_hash)


@pytest.mark.parametrize("password", ["short", "字" * 25])
async def test_registration_rejects_short_or_over_bcrypt_limit(api, password):
    client, _provider, _factory = api
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "length@example.test",
            "password": password,
        },
    )
    assert response.status_code == 422


@pytest.mark.parametrize("token_kind", ["missing", "invalid", "expired", "unknown", "inactive"])
async def test_invalid_or_missing_identity_is_401(api, token_kind):
    client, _provider, factory = api
    headers = await account(client, "identity@example.test")
    if token_kind == "missing":
        headers = {}
    elif token_kind == "invalid":
        headers = {"Authorization": "Bearer bad-token"}
    elif token_kind == "unknown":
        headers = {"Authorization": f"Bearer {create_access_token('999999')}"}
    elif token_kind == "expired":
        # 先签发极短令牌，再用本地固定时间替换声明，不等待真实时间流逝。
        from datetime import UTC, datetime

        from jose import jwt

        token = create_access_token("1", timedelta(seconds=1))
        claims = jwt.get_unverified_claims(token)
        claims["exp"] = int(datetime.now(UTC).timestamp()) - 10
        expired = jwt.encode(claims, settings.secret_key.get_secret_value(), algorithm="HS256")
        headers = {"Authorization": f"Bearer {expired}"}
    else:
        async with factory() as session:
            user = await session.scalar(select(User).where(User.email == "identity@example.test"))
            user.is_active = False
            await session.commit()
    response = await client.get("/api/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_project_defaults_crud_and_owner_filter(owned):
    client, owner, project_id, _provider, factory = owned
    stranger = await account(client, "stranger@example.test")
    async with factory() as session:
        pages = (await session.scalars(select(Page).where(Page.project_id == project_id))).all()
        assert [(page.index, page.layout) for page in pages] == [(0, "2x2")]
        panels = (
            await session.scalars(
                select(Panel).where(Panel.project_id == project_id).order_by(Panel.index)
            )
        ).all()
        assert [panel.index for panel in panels] == [0, 1, 2, 3]
        assert all(panel.page_id == pages[0].id for panel in panels)
        assert all(
            panel.scene == panel.action == panel.expression == panel.shot == panel.dialogue == ""
            for panel in panels
        )
    assert (await client.get("/api/projects", headers=stranger)).json() == []
    assert [item["id"] for item in (await client.get("/api/projects", headers=owner)).json()] == [
        project_id
    ]
    assert (await client.get(f"/api/projects/{project_id}", headers=owner)).status_code == 200
    changed = await client.patch(
        f"/api/projects/{project_id}",
        headers=owner,
        json={
            "title": "已修改",
            "genre": "奇幻",
            "style": "水彩",
            "language": "zh-TW",
        },
    )
    assert changed.status_code == 200
    assert changed.json()["title"] == "已修改" and changed.json()["style"] == "水彩"
    await create_character(client, owner, project_id)
    assert (await client.delete(f"/api/projects/{project_id}", headers=owner)).status_code == 204
    assert (await client.get(f"/api/projects/{project_id}", headers=owner)).status_code == 404
    async with factory() as session:
        for model in (Project, Page, Panel, Character):
            assert await session.scalar(select(func.count()).select_from(model)) == 0


@pytest.mark.parametrize(
    "operation",
    [
        "get",
        "patch",
        "delete",
        "create_character",
        "upload_reference",
        "inspiration",
        "storyboard",
        "list_characters",
        "patch_character",
        "delete_character",
        "apply_inspiration",
        "get_storyboard",
    ],
)
async def test_cross_owner_matrix_each_operation_returns_404(owned, operation):
    client, owner, project_id, provider, factory = owned
    stranger = await account(client, "stranger@example.test")
    character_id = await create_character(client, owner, project_id)
    base = f"/api/projects/{project_id}"
    operations = {
        "get": ("GET", base, {}),
        "patch": ("PATCH", base, {"json": {"title": "越权"}}),
        "delete": ("DELETE", base, {}),
        "create_character": (
            "POST",
            f"{base}/characters",
            {
                "json": {"name": "越权", "appearance_anchor": "不应创建"},
            },
        ),
        "upload_reference": (
            "POST",
            f"{base}/characters/{character_id}/reference",
            {
                "files": {"file": ("original.png", picture_bytes(), "image/png")},
            },
        ),
        "inspiration": ("POST", f"{base}/inspiration", {}),
        "storyboard": ("POST", f"{base}/storyboard", {}),
        "list_characters": ("GET", f"{base}/characters", {}),
        "patch_character": (
            "PATCH",
            f"{base}/characters/{character_id}",
            {
                "json": {"name": "越权"},
            },
        ),
        "delete_character": ("DELETE", f"{base}/characters/{character_id}", {}),
        "apply_inspiration": (
            "POST",
            f"{base}/inspiration/apply",
            {
                "json": {
                    "title": "越权",
                    "logline": "越权",
                    "style_prompt": "越权",
                    "beats": ["起", "承", "转", "合"],
                },
            },
        ),
        "get_storyboard": ("GET", f"{base}/storyboard", {}),
    }
    before = await panel_snapshot(factory, project_id)
    method, url, kwargs = operations[operation]
    response = await client.request(method, url, headers=stranger, **kwargs)
    # 每个矩阵操作均作为独立测试案例断言，而非只比较一个汇总状态码列表。
    assert response.status_code == 404, operation
    assert response.json() == {"detail": "项目不存在"}
    assert await panel_snapshot(factory, project_id) == before
    assert provider.calls == []


@pytest.mark.parametrize(
    "method,path,kwargs",
    [
        ("GET", "/api/projects", {}),
        ("POST", "/api/projects", {"json": {"title": "甲", "genre": "日常", "style": "线稿"}}),
        ("GET", "/api/projects/1", {}),
        ("PATCH", "/api/projects/1", {"json": {"title": "甲"}}),
        ("DELETE", "/api/projects/1", {}),
        ("GET", "/api/projects/1/characters", {}),
        (
            "POST",
            "/api/projects/1/characters",
            {"json": {"name": "甲", "appearance_anchor": "蓝帽"}},
        ),
        ("PATCH", "/api/projects/1/characters/1", {"json": {"name": "甲"}}),
        ("DELETE", "/api/projects/1/characters/1", {}),
        (
            "POST",
            "/api/projects/1/characters/1/reference",
            {
                "files": {"file": ("a.png", b"fake", "image/png")},
            },
        ),
        ("POST", "/api/projects/1/inspiration", {}),
        (
            "POST",
            "/api/projects/1/inspiration/apply",
            {
                "json": {
                    "title": "甲",
                    "logline": "一句话",
                    "style_prompt": "线稿",
                    "beats": ["起", "承", "转", "合"],
                }
            },
        ),
        ("POST", "/api/projects/1/storyboard", {}),
        ("GET", "/api/projects/1/storyboard", {}),
    ],
)
async def test_all_project_routes_require_auth(api, method, path, kwargs):
    client, _provider, _factory = api
    assert (await client.request(method, path, **kwargs)).status_code == 401


async def test_first_project_accepts_idea_and_rejects_unsupported_formats(owned):
    client, headers, _project_id, provider, _factory = owned
    body = {
        "title": "海边车票",
        "genre": "日常",
        "style": "黑白漫画",
        "idea": "  一只猫在雨夜去海边。  ",
        "format": "four_panel",
    }
    public = await client.get("/api/studio/capabilities")
    assert public.json() == {"text": "demo", "images": "demo", "reference": "mock"}
    created = await client.post("/api/projects", headers=headers, json=body)
    assert created.status_code == 201
    project = created.json()
    assert project["idea"] == body["idea"].strip() and project["format"] == "four_panel"
    assert not provider.calls
    base = f"/api/projects/{project['id']}"
    response = await client.post(f"{base}/inspiration", headers=headers)
    assert response.status_code == 200
    assert json.loads(provider.calls[-1]["user"])["idea"] == body["idea"].strip()
    for update in ({"idea": "猫" * 501}, {"format": "graphic_novel"}):
        invalid = await client.post("/api/projects", headers=headers, json={**body, **update})
        assert invalid.status_code == 422


async def test_inspiration_apply_storyboard_and_skill_injection(owned):
    client, headers, project_id, provider, _factory = owned
    character_id = await create_character(client, headers, project_id)
    response = await client.post(f"/api/projects/{project_id}/inspiration", headers=headers)
    assert response.status_code == 200
    candidates = response.json()["candidates"]
    assert len(candidates) == 3 and all(len(candidate["beats"]) == 4 for candidate in candidates)
    applied = await client.post(
        f"/api/projects/{project_id}/inspiration/apply", headers=headers, json=candidates[0]
    )
    assert applied.status_code == 200
    assert [panel["scene"] for panel in applied.json()["panels"]] == candidates[0]["beats"]
    project = (await client.get(f"/api/projects/{project_id}", headers=headers)).json()
    assert project["title"] == candidates[0]["title"]
    assert project["style"] == candidates[0]["style_prompt"]
    generated = await client.post(f"/api/projects/{project_id}/storyboard", headers=headers)
    assert generated.status_code == 200 and len(generated.json()["panels"]) == 4
    for panel in generated.json()["panels"]:
        assert all(panel[key].strip() for key in ("scene", "action", "expression", "shot"))
        assert len(panel["dialogue"]) <= 60
    current = await client.get(f"/api/projects/{project_id}/storyboard", headers=headers)
    assert current.json() == generated.json()
    skills = (await client.get("/api/skills")).json()
    assert skills[0]["name"] == "comic-panel-grammar"
    for call in provider.calls:
        assert skills[0]["content"] in call["system"]
        assert "不强求反转" in call["system"]
        assert "无声格用空字符串" in call["system"]
    context = json.loads(provider.calls[-1]["user"])
    assert context["beats"] == candidates[0]["beats"]
    assert context["characters"] == [{"name": "主角", "appearance_anchor": "红色围巾"}]
    assert character_id > 0


@pytest.mark.parametrize(
    "bad_kind",
    [
        "missing_field",
        "two_candidates",
        "three_beats",
        "five_beats",
        "empty",
        "wrong_type",
        "extra",
    ],
)
async def test_bad_inspiration_is_502_and_database_unchanged(owned, bad_kind):
    client, headers, project_id, provider, factory = owned
    good = await provider.complete_json("", "", {"properties": {"candidates": {}}})
    if bad_kind == "missing_field":
        del good["candidates"][2]["logline"]
    elif bad_kind == "two_candidates":
        good["candidates"].pop()
    elif bad_kind == "three_beats":
        good["candidates"][2]["beats"].pop()
    elif bad_kind == "five_beats":
        good["candidates"][2]["beats"].append("多余")
    elif bad_kind == "empty":
        good["candidates"][2]["title"] = "  "
    elif bad_kind == "wrong_type":
        good["candidates"][2]["logline"] = 123
    else:
        good["candidates"][2]["unknown"] = "不允许"
    provider.responses.append(good)
    before = await panel_snapshot(factory, project_id)
    response = await client.post(f"/api/projects/{project_id}/inspiration", headers=headers)
    assert response.status_code == 502 and "模型返回结构不合法" in response.json()["detail"]
    assert len(response.json()["detail"]) > len("模型返回结构不合法：")
    assert "candidates" not in response.json()
    assert await panel_snapshot(factory, project_id) == before


@pytest.mark.parametrize("populated", [False, True])
@pytest.mark.parametrize(
    "bad_kind",
    [
        "three_panels",
        "five_panels",
        "missing_field",
        "empty",
        "long_dialogue",
        "wrong_type",
        "extra",
    ],
)
async def test_bad_storyboard_is_502_without_any_database_write(owned, populated, bad_kind):
    client, headers, project_id, provider, factory = owned
    if populated:
        assert (
            await client.post(f"/api/projects/{project_id}/storyboard", headers=headers)
        ).status_code == 200
    bad = await provider.complete_json("", "", {"properties": {"panels": {}}})
    bad["panels"][0]["scene"] = "这个合法改动也不得被部分写入"
    if bad_kind == "three_panels":
        bad["panels"].pop()
    elif bad_kind == "five_panels":
        bad["panels"].append(bad["panels"][0].copy())
    elif bad_kind == "missing_field":
        del bad["panels"][3]["action"]
    elif bad_kind == "empty":
        bad["panels"][3]["expression"] = " \n "
    elif bad_kind == "long_dialogue":
        bad["panels"][3]["dialogue"] = "字" * 61
    elif bad_kind == "wrong_type":
        bad["panels"][3]["shot"] = 123
    else:
        bad["panels"][3]["unknown"] = "不允许"
    provider.responses.append(bad)
    before = await panel_snapshot(factory, project_id)
    failed = await client.post(f"/api/projects/{project_id}/storyboard", headers=headers)
    assert failed.status_code == 502
    assert "模型返回结构不合法" in failed.json()["detail"]
    assert "panels" not in failed.json()
    assert len(before) == 4 and await panel_snapshot(factory, project_id) == before


async def test_storyboard_accepts_exactly_sixty_characters(owned):
    client, headers, project_id, provider, _factory = owned
    data = await provider.complete_json("", "", {"properties": {"panels": {}}})
    data["panels"][0]["dialogue"] = "字" * 60
    provider.responses.append(data)
    result = await client.post(f"/api/projects/{project_id}/storyboard", headers=headers)
    assert result.status_code == 200
    assert len(result.json()["panels"][0]["dialogue"]) == 60


async def test_character_crud_and_same_owner_cross_project_isolation(owned):
    client, headers, project_id, _provider, _factory = owned
    character_id = await create_character(client, headers, project_id)
    root = f"/api/projects/{project_id}/characters"
    assert [item["id"] for item in (await client.get(root, headers=headers)).json()] == [
        character_id
    ]
    changed = await client.patch(
        f"{root}/{character_id}",
        headers=headers,
        json={"name": "新名字", "appearance_anchor": "蓝帽子"},
    )
    assert changed.status_code == 200 and changed.json()["appearance_anchor"] == "蓝帽子"
    other = await create_project(client, headers, "另一项目")
    wrong = f"/api/projects/{other}/characters/{character_id}"
    assert (await client.patch(wrong, headers=headers, json={"name": "跨项目"})).status_code == 404
    assert (await client.delete(wrong, headers=headers)).status_code == 404
    assert (
        await client.post(
            f"{wrong}/reference",
            headers=headers,
            files={
                "file": ("a.png", picture_bytes(), "image/png"),
            },
        )
    ).status_code == 404
    assert (await client.delete(f"{root}/{character_id}", headers=headers)).status_code == 204
    assert (await client.get(root, headers=headers)).json() == []


@pytest.mark.parametrize("image_format,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg")])
async def test_reference_image_metadata_and_uuid_filename(owned, image_format, mime):
    client, headers, project_id, _provider, factory = owned
    character_id = await create_character(client, headers, project_id)
    content = picture_bytes(image_format)
    response = await client.post(
        f"/api/projects/{project_id}/characters/{character_id}/reference",
        headers=headers,
        files={"file": ("../../client-original-name.png", content, mime)},
    )
    assert response.status_code == 201
    asset = response.json()
    assert (asset["kind"], asset["width"], asset["height"], asset["mime"]) == (
        "reference",
        8,
        6,
        mime,
    )
    assert asset["bytes"] == len(content)
    assert asset["sha256"] == hashlib.sha256(content).hexdigest()
    path = Path(asset["storage_path"])
    assert "client-original-name" not in str(path)
    assert path.parent == settings.asset_directory
    assert len(path.stem) == 32 and int(path.stem, 16) >= 0
    assert path.read_bytes() == content
    async with factory() as session:
        saved = await session.get(Asset, asset["id"])
        character = await session.get(Character, character_id)
        assert character.reference_asset_id == saved.id
        assert saved.owner_id == (await session.get(Project, project_id)).owner_id


@pytest.mark.parametrize("bad_kind", ["eleven_mb", "text", "forged", "mismatch", "corrupt"])
async def test_reference_rejects_size_and_non_images_without_residue(owned, bad_kind):
    client, headers, project_id, _provider, factory = owned
    character_id = await create_character(client, headers, project_id)
    mime, content, status = "image/png", b"not an image", 415
    if bad_kind == "eleven_mb":
        content, status = b"0" * (11 * 1024 * 1024), 413
    elif bad_kind == "text":
        mime = "text/plain"
    elif bad_kind == "mismatch":
        content = picture_bytes("JPEG")
    elif bad_kind == "corrupt":
        content = picture_bytes()[:30]
    response = await client.post(
        f"/api/projects/{project_id}/characters/{character_id}/reference",
        headers=headers,
        files={"file": ("original.png", content, mime)},
    )
    assert response.status_code == status
    if status == 413:
        assert "10MB" in response.json()["detail"]
    assert list(settings.asset_directory.glob("*")) == []
    async with factory() as session:
        assert await session.scalar(select(func.count()).select_from(Asset)) == 0
        assert (await session.get(Character, character_id)).reference_asset_id is None


async def test_exact_ten_mb_reference_is_accepted(owned):
    client, headers, project_id, _provider, _factory = owned
    character_id = await create_character(client, headers, project_id)
    # PNG 允许尾随字节；图片内容有效，文件总字节数精确触达上传上限。
    picture = picture_bytes()
    content = picture + b"\0" * (10 * 1024 * 1024 - len(picture))
    response = await client.post(
        f"/api/projects/{project_id}/characters/{character_id}/reference",
        headers=headers,
        files={"file": ("boundary.png", content, "image/png")},
    )
    assert response.status_code == 201
    assert response.json()["bytes"] == 10 * 1024 * 1024


async def test_failed_reference_replacement_preserves_existing_asset(owned):
    client, headers, project_id, _provider, factory = owned
    character_id = await create_character(client, headers, project_id)
    url = f"/api/projects/{project_id}/characters/{character_id}/reference"
    first = await client.post(
        url,
        headers=headers,
        files={
            "file": ("first.png", picture_bytes(), "image/png"),
        },
    )
    assert first.status_code == 201
    failed = await client.post(
        url,
        headers=headers,
        files={
            "file": ("bad.png", b"fake picture", "image/png"),
        },
    )
    assert failed.status_code == 415
    async with factory() as session:
        character = await session.get(Character, character_id)
        assert character.reference_asset_id == first.json()["id"]
        assert await session.scalar(select(func.count()).select_from(Asset)) == 1
    assert list(settings.asset_directory.glob("*")) == [Path(first.json()["storage_path"])]

"""Event workbench contracts: real sources, privacy, stable order, quota and references."""

from io import BytesIO

from PIL import Image
from sqlalchemy import select, update
from test_phase1_api import account, picture_bytes
from test_phase1_api import api as api
from test_phase1_api import owned as owned
from test_phase2 import browser as browser
from test_phase2 import drain

from app.core.config import settings
from app.core.project_formats import CANVAS, canvas_size
from app.models import GenerationJob, PanelVersion, User
from app.providers.fake_image import FakeImageProvider
from app.worker.main import GenerationWorker


async def event_project(client, headers, name="buffet-60cm"):
    response = await client.post(f"/api/studio/events/{name}/adapt", headers=headers)
    assert response.status_code == 201, response.text
    project = response.json()
    assert project["format"] == "event_story" and project["source_event"]["id"] == name
    return f"/api/projects/{project['id']}"


async def shots(client, headers, base):
    response = await client.get(base + "/storyboard", headers=headers)
    assert response.status_code == 200
    panels = response.json()["panels"]
    assert [p["index"] for p in panels] == list(range(len(panels)))
    return panels


async def test_catalog_and_reading_order(owned):
    client, headers, old_id, provider, _ = owned
    assert (await client.get("/api/studio/events")).status_code == 401
    events = (await client.get("/api/studio/events", headers=headers)).json()
    assert len(events) >= 5
    assert all(e["source_url"].startswith("https://") and e["facts"] for e in events)
    base = await event_project(client, headers)
    assert (await client.get(base, headers=headers)).json()["source_event"] == events[0]
    assert "恰好 4 格" not in provider.calls[-1]["system"]
    assert "不能从报道认定" in provider.calls[-1]["user"]
    panels = await shots(client, headers, base)
    ids = [p["id"] for p in panels]
    assert len(ids) == 6
    edit = {"expected": ids, "panel_id": ids[1], "operation": "earlier"}
    old = await client.post(f"/api/projects/{old_id}/sequence", json=edit, headers=headers)
    assert old.status_code == 409
    stranger = await account(client, "not-owner@example.test")
    assert (await client.post(base + "/sequence", json=edit, headers=stranger)).status_code == 404
    moved = (await client.post(base + "/sequence", json=edit, headers=headers)).json()["panels"]
    assert [p["id"] for p in moved] == [ids[1], ids[0], *ids[2:]]
    assert (await client.post(base + "/sequence", json=edit, headers=headers)).status_code == 409
    edit.update(expected=[p["id"] for p in moved], operation="insert")
    added = (await client.post(base + "/sequence", json=edit, headers=headers)).json()["panels"]
    assert len(added) == 7 and added[1]["id"] not in ids
    edit.update(expected=[p["id"] for p in added], operation="remove", panel_id=added[1]["id"])
    assert (await client.post(base + "/sequence", json=edit, headers=headers)).status_code == 200
    assert await shots(client, headers, base) == moved
    patch = await client.patch(
        base + f"/panels/{added[1]['id']}", json={"dialogue": "已移除"}, headers=headers
    )
    assert patch.status_code == 404
    patch = await client.patch(base + f"/panels/{ids[0]}", json={"dialogue": "走"}, headers=headers)
    assert patch.json()["index"] == 1


async def test_import_is_private_no_fetch_and_has_bounds(owned):
    client, headers, _, _, _ = owned
    body = dict(
        title="原创事件",
        source_name="示例媒体",
        source_url="https://example.test/article",
        published_at="2026-12-07",
        summary="经过",
        facts=["开头", "结尾"],
        unknowns=["未知"],
    )
    url = "/api/studio/events/import"
    for invalid in [
        {"source_url": "javascript:alert(1)"},
        {"facts": ["缺结尾"]},
        {"facts": ["太多"] * 17},
        {"published_at": "昨天"},
    ]:
        assert (await client.post(url, headers=headers, json=body | invalid)).status_code == 422
    response = await client.post(url, headers=headers, json=body)
    assert response.status_code == 201
    project = response.json()
    assert project["source_event"]["unknowns"] == ["未知"]
    base = f"/api/projects/{project['id']}"
    panels = await shots(client, headers, base)
    assert [p["action"] for p in panels] == body["facts"]
    edit = {
        "operation": "remove",
        "expected": [p["id"] for p in panels],
        "panel_id": panels[0]["id"],
    }
    assert (await client.post(base + "/sequence", headers=headers, json=edit)).status_code == 422
    stranger = await account(client, "not-owner@example.test")
    assert (await client.get(base, headers=stranger)).status_code == 404
    assert "原创事件" not in (await client.get("/api/studio/events", headers=stranger)).text


async def test_event_images_reference_queue_export(owned, monkeypatch, browser):
    client, headers, _, _, factory = owned
    monkeypatch.setattr(settings, "image_provider", "mock")
    monkeypatch.setattr(settings, "max_concurrent_jobs", 2)
    base = await event_project(client, headers)
    project = (await client.get(base, headers=headers)).json()
    character = (await client.get(base + "/characters", headers=headers)).json()[0]
    char_path = base + "/characters/" + str(character["id"])
    image = await client.post(
        char_path + "/reference",
        headers=headers,
        files={"file": ("look.png", picture_bytes(), "image/png")},
    )
    asset_id = image.json()["id"]
    approved = await client.put(
        char_path + "/review", headers=headers, json={"asset_id": asset_id, "approved": True}
    )
    assert approved.json()["approved"]
    async with factory() as db:
        await db.execute(update(User).values(daily_quota=5))
        await db.commit()
    batch_headers = headers | {"Idempotency-Key": "six"}
    assert (await client.post(base + "/generate", headers=batch_headers)).status_code == 429
    async with factory() as db:
        await db.execute(update(User).values(daily_quota=6))
        await db.commit()
    jobs = await client.post(base + "/generate", headers=batch_headers)
    assert jobs.status_code == 200 and len(jobs.json()) == 6
    again = await client.post(base + "/generate", headers=batch_headers)
    assert again.json() == jobs.json()
    duplicate = await client.post(base + "/generate", headers=headers | {"Idempotency-Key": "dup"})
    assert duplicate.status_code == 409
    async with factory() as db:
        queued = (await db.scalars(select(GenerationJob))).all()
        assert len(queued) == 6
        for job in queued:
            assert job.reference_asset_id == asset_id
            assert project["source_event"]["props"] in job.prompt
            assert project["source_event"]["cast"] in job.prompt
    provider = FakeImageProvider()
    worker = GenerationWorker(factory.kw["bind"], factory, provider)
    await drain(worker)
    assert len(provider.calls) == 6 and all(c["kind"] == "edit" for c in provider.calls)
    before = await shots(client, headers, base)
    order = [p["id"] for p in before]
    edit = {"operation": "later", "expected": order, "panel_id": order[1]}
    assert (await client.post(base + "/sequence", headers=headers, json=edit)).status_code == 200
    after = await shots(client, headers, base)
    assert after[2]["current_version_id"] == before[1]["current_version_id"]
    assert after[1]["id"] == before[2]["id"]
    other = await client.post(base + "/compose", headers=headers, json={"layout": "2x2"})
    assert other.status_code == 409
    result = await client.post(base + "/compose", headers=headers)
    assert result.status_code == 200, result.text
    asset = await client.get("/api/assets/" + str(result.json()["id"]), headers=headers)
    with Image.open(BytesIO(asset.content)) as png:
        assert png.size == (888, 5208)
    assert (await client.get(base + "/renders/latest", headers=headers)).json()["layout"] == "strip"
    edit.update(expected=[p["id"] for p in after], operation="remove")
    assert (await client.post(base + "/sequence", headers=headers, json=edit)).status_code == 200
    assert (await client.get(base + "/renders/latest", headers=headers)).json() is None
    async with factory() as db:
        assert len((await db.scalars(select(PanelVersion))).all()) == 6


def test_legacy_strip_preserves_dimensions():
    assert canvas_size("strip", 4) == CANVAS["strip"] == (888, 3444)
    assert canvas_size("strip", 16) == (888, 13848)


async def test_real_event_anchor_five_independent_edits_and_ref_change(owned, monkeypatch):
    import base64
    from email import policy
    from email.parser import BytesParser

    import httpx
    from pydantic import SecretStr

    from app.providers.openai_compat_image import OpenAICompatImageProvider

    client, headers, _, _, factory = owned
    model = "gpt-image-2.6-sunburst"
    monkeypatch.setattr(settings, "image_provider", "openai_compat")
    monkeypatch.setattr(settings, "image_model", model)
    monkeypatch.setattr(settings, "image_base_url", "https://image.test/v1")
    monkeypatch.setattr(settings, "image_reference_mode", "edit")
    monkeypatch.setattr(settings, "image_api_key", SecretStr(""))
    base = await event_project(client, headers)
    art = picture_bytes()
    panels = await shots(client, headers, base)
    paths = [base + f"/panels/{p['id']}" for p in panels]
    bh = headers | {"Idempotency-Key": "real-five"}
    failed = await client.post(base + "/generate", headers=bh)
    assert failed.status_code == 409 and "API" in failed.json()["detail"]
    caps = (await client.get("/api/studio/capabilities")).json()
    assert caps["images"] == "unconfigured" and caps["reference"] == "off"
    monkeypatch.setattr(settings, "image_api_key", SecretStr("test-placeholder"))
    failed = await client.post(paths[0] + "/generate", headers=bh)
    assert failed.status_code == 409 and "批准" in failed.json()["detail"]
    character = (await client.get(base + "/characters", headers=headers)).json()[0]
    ref_path = base + f"/characters/{character['id']}"

    async def upload_and_approve():
        result = await client.post(
            ref_path + "/reference",
            headers=headers,
            files={"file": ("approved.png", art, "image/png")},
        )
        ref_id = result.json()["id"]
        review = await client.put(
            ref_path + "/review", headers=headers, json={"asset_id": ref_id, "approved": True}
        )
        assert review.json()["approved"]
        return ref_id

    ref = await upload_and_approve()
    requests = []

    def respond(request):
        # Verified at the wire: a single approved file, not the previous shot.
        assert request.url.path == "/v1/images/edits"
        body = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode() + request.content
        )
        fields = {
            part.get_param("name", header="content-disposition"): part for part in body.iter_parts()
        }
        assert [p.get_param("name", header="content-disposition") for p in body.iter_parts()].count(
            "image[]"
        ) == 1
        assert fields["image[]"].get_payload(decode=True) == art
        assert fields["model"].get_content().strip() == model
        assert fields["size"].get_content().strip() == "1024x1024"
        assert "输出" not in fields and "response_format" not in fields
        requests.append(fields["prompt"].get_payload(decode=True).decode("utf-8"))
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(art).decode()}]})

    worker = GenerationWorker(
        factory.kw["bind"],
        factory,
        OpenAICompatImageProvider(transport=httpx.MockTransport(respond)),
    )
    anchor = await client.post(paths[4] + "/use-reference", headers=headers)
    assert anchor.status_code == 200 and anchor.json()["current_version_id"]
    assert (await client.post(paths[2] + "/use-reference", headers=headers)).status_code == 409
    assert requests == []
    batch = await client.post(base + "/generate", headers=bh)
    assert batch.status_code == 200 and len(batch.json()) == 5
    edit_during = await client.put(
        ref_path + "/review", headers=headers, json={"asset_id": ref, "approved": False}
    )
    assert edit_during.status_code == 409
    await drain(worker)
    assert len(requests) == len(set(requests)) == 5
    assert all("唯一主参考" in prompt for prompt in requests)
    before = await shots(client, headers, base)
    update_shot = await client.patch(paths[0], headers=headers, json={"action": "靠近手机"})
    assert update_shot.json()["current_version_id"] is None
    redraw = await client.post(
        paths[0] + "/regenerate", headers=headers | {"Idempotency-Key": "redraw"}
    )
    assert redraw.status_code == 200
    await drain(worker)
    assert len(requests) == 6 and "靠近手机" in requests[-1]
    after = await shots(client, headers, base)
    assert after[0]["current_version_id"] != before[0]["current_version_id"]
    assert after[1:] == before[1:]
    assert await upload_and_approve() != ref
    assert all(p["current_version_id"] is None for p in await shots(client, headers, base))
    assert (await client.post(base + "/compose", headers=headers)).status_code == 409
    history = (await client.get(paths[0] + "/versions", headers=headers)).json()
    assert len(history) == 2 and all(v["reference_asset_id"] == ref for v in history)
    assert (
        await client.post(paths[0] + f"/versions/{history[0]['id']}/select", headers=headers)
    ).status_code == 409


async def test_real_worker_will_not_execute_old_mock_job_without_reference(owned, monkeypatch):
    from pydantic import SecretStr

    client, headers, _, _, factory = owned
    monkeypatch.setattr(settings, "image_provider", "mock")
    base = await event_project(client, headers)
    panel = (await shots(client, headers, base))[0]
    response = await client.post(
        base + f"/panels/{panel['id']}/generate",
        headers=headers | {"Idempotency-Key": "old-demo"},
    )
    assert response.status_code == 200
    monkeypatch.setattr(settings, "image_provider", "openai_compat")
    monkeypatch.setattr(settings, "image_reference_mode", "edit")
    monkeypatch.setattr(settings, "image_model", "gpt-image-2.6-sunburst")
    monkeypatch.setattr(settings, "image_base_url", "https://image.test/v1")
    monkeypatch.setattr(settings, "image_api_key", SecretStr("test-placeholder"))
    provider = FakeImageProvider()
    worker = GenerationWorker(factory.kw["bind"], factory, provider)
    await drain(worker)
    assert provider.calls == []
    job = (await client.get(base + "/jobs", headers=headers)).json()[0]
    assert job["status"] == "failed" and job["attempts"] == 0

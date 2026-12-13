"""Reference samples only use the no-reference generation exception once and require approval."""

import asyncio

import httpx
from pydantic import SecretStr
from sqlalchemy import update
from test_event_story import event_project, shots
from test_phase1_api import account
from test_phase1_api import api as api
from test_phase1_api import owned as owned
from test_phase2 import drain

from app.core.config import settings
from app.models import User
from app.providers.fake_image import FakeImageProvider
from app.worker.main import GenerationWorker


def configured(monkeypatch):
    # The worker always receives an explicit fake provider below.
    monkeypatch.setattr(settings, "image_provider", "openai_compat")
    monkeypatch.setattr(settings, "image_base_url", "https://image.test/v1")
    monkeypatch.setattr(settings, "image_api_key", SecretStr("test-fixture"))
    monkeypatch.setattr(settings, "image_model", "gpt-image-2.6-sunburst")
    monkeypatch.setattr(settings, "image_reference_mode", "edit")


def worker_for(factory, provider):
    return GenerationWorker(factory.kw["bind"], factory, provider)


async def test_sample_approval_adopts_original_and_other_shots_reuse_reference(owned, monkeypatch):
    configured(monkeypatch)
    client, headers, legacy_pid, _, factory = owned
    base = await event_project(client, headers)
    board = await shots(client, headers, base)
    target = board[2]
    body = {"panel_id": target["id"]}
    endpoint = base + "/reference-sample"
    key = headers | {"Idempotency-Key": "first"}

    def sub(suffix):
        return headers | {"Idempotency-Key": suffix}

    outsider = await account(client, "outsider@example.test")
    denied = await client.post(
        endpoint, headers=outsider | {"Idempotency-Key": "private"}, json=body
    )
    assert denied.status_code == 404
    legacy = await client.post(
        f"/api/projects/{legacy_pid}/reference-sample", headers=key, json=body
    )
    assert legacy.status_code == 409
    assert (await client.post(base + "/generate", headers=sub("locked"))).status_code == 409
    assert (await client.post(endpoint, headers=headers, json=body)).status_code == 422
    first, repeat = await asyncio.gather(
        client.post(endpoint, headers=key, json=body),
        client.post(endpoint, headers=sub("another click"), json=body),
    )
    assert first.status_code == repeat.status_code == 202
    assert first.json()["job_id"] == repeat.json()["job_id"]
    job_id = first.json()["job_id"]
    confirm = endpoint + f"/{job_id}/approve"
    assert (await client.post(confirm, headers=headers)).status_code == 409
    provider = FakeImageProvider()
    worker = worker_for(factory, provider)
    await drain(worker)
    assert [x["kind"] for x in provider.calls] == ["generate"]
    assert "主参考样片" in provider.calls[0]["prompt"]
    assert target["dialogue"] not in provider.calls[0]["prompt"]
    jobs = (await client.get(base + "/jobs", headers=headers)).json()
    result = jobs[0]
    assert result["status"] == "succeeded" and result["attempts"] == 1
    assert len(jobs) == 1
    source = f"/api/assets/{result['candidate_asset_id']}"
    assert (await client.get(source, headers=headers)).headers["content-type"] == "image/png"
    assert (await client.get(source, headers=outsider)).status_code == 404
    assert await shots(client, headers, base) == board
    assert (await client.post(base + "/generate", headers=sub("still-locked"))).status_code == 409
    replay = await client.post(endpoint, headers=sub("another replay"), json=body)
    assert replay.json()["job_id"] == job_id
    # Text-only edits don't obsolete the clean candidate.
    assert (
        await client.patch(
            base + f"/panels/{target['id']}", headers=headers, json={"dialogue": "新对白"}
        )
    ).status_code == 200
    approved = await client.post(confirm, headers=headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["current_version_id"] is not None
    assert (await client.post(confirm, headers=headers)).json() == approved.json()
    assert (
        await client.post(endpoint, headers=sub("already approved"), json=body)
    ).status_code == 409
    batch = await client.post(base + "/generate", headers=sub("remaining"))
    assert batch.status_code == 200, batch.text
    assert len(batch.json()) == 5
    await drain(worker)
    assert [x["kind"] for x in provider.calls] == ["generate"] + ["edit"] * 5
    versions = (await client.get(base + f"/panels/{target['id']}/versions", headers=headers)).json()
    assert len(versions) == 1
    assert (
        versions[0]["asset_id"] == versions[0]["reference_asset_id"] == result["candidate_asset_id"]
    )


async def test_configuration_quota_failure_redo_and_visual_change(owned, monkeypatch):
    configured(monkeypatch)
    client, headers, _, _, factory = owned
    base = await event_project(client, headers)
    panel = (await shots(client, headers, base))[2]
    endpoint = base + "/reference-sample"
    body = {"panel_id": panel["id"]}

    def sub(suffix):
        return headers | {"Idempotency-Key": suffix}

    monkeypatch.setattr(settings, "image_reference_mode", "off")
    assert (await client.post(endpoint, headers=sub("no-edit"), json=body)).status_code == 409
    monkeypatch.setattr(settings, "image_reference_mode", "edit")
    async with factory() as db:
        await db.execute(update(User).values(daily_quota=0))
        await db.commit()
    assert (await client.post(endpoint, headers=sub("over-quota"), json=body)).status_code == 429
    async with factory() as db:
        await db.execute(update(User).values(daily_quota=20))
        await db.commit()

    class FailingProvider(FakeImageProvider):
        async def generate(self, prompt, size):
            self.calls.append({"kind": "generate"})
            raise httpx.ReadTimeout("模拟超时")

    bad = FailingProvider()
    failed = await client.post(endpoint, headers=sub("failed"), json=body)
    await drain(worker_for(factory, bad))
    assert len(bad.calls) == 1
    previous = failed.json()["job_id"]
    pending = (await client.get(base + "/jobs", headers=headers)).json()[0]
    assert pending["status"] == "failed" and pending["candidate_asset_id"] is None
    assert (await client.post(endpoint, headers=sub("retry"), json=body)).json()[
        "job_id"
    ] == previous
    good = FakeImageProvider()
    new = await client.post(
        endpoint, headers=sub("explicit-retry"), json={**body, "replace_job_id": previous}
    )
    next_id = new.json()["job_id"]
    assert next_id != previous
    await drain(worker_for(factory, good))
    assert (
        await client.patch(
            base + f"/panels/{panel['id']}", headers=headers, json={"action": "改动画面"}
        )
    ).status_code == 200
    stale = await client.post(endpoint + f"/{next_id}/approve", headers=headers)
    assert stale.status_code == 409 and "已改动" in stale.json()["detail"]
    assert all(p["current_version_id"] is None for p in await shots(client, headers, base))

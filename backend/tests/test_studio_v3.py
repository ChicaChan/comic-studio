"""Exercise API, SQLite jobs, actual multipart encoding and offline transport."""

import base64
import json
from email.parser import BytesParser
from email.policy import default
from io import BytesIO

import httpx
import pytest
from PIL import Image
from test_image_provider import picture
from test_phase1_api import api as api
from test_phase1_api import owned as owned
from test_phase2 import drain, submit
from test_phase2 import phase2 as phase2

from app.core.config import settings
from app.providers.openai_compat_image import OpenAICompatImageProvider
from app.worker.main import GenerationWorker


async def test_pitch_to_four_panels_single_call(owned):
    client, headers, _, provider, _ = owned
    path = "/api/studio/pitches"
    assert (await client.post(path, json={})).status_code == 401
    body = {"material": "猫和手机", "tone": "脑洞", "avoid": ["开会"]}
    cards = (await client.post(path, json=body, headers=headers)).json()["pitches"]
    assert len({c["mechanism"] for c in cards}) == 3
    assert json.loads(provider.calls[0]["user"])["material"] == body["material"]
    pitch = cards[0]
    created = await client.post(
        "/api/projects",
        headers=headers,
        json={
            "title": pitch["title"],
            "style": pitch["style"],
            "genre": pitch["mechanism"],
            "pitch": pitch,
        },
    )
    base = "/api/projects/" + str(created.json()["id"])
    panels = (await client.get(base + "/storyboard", headers=headers)).json()["panels"]
    for p, draft in zip(panels, pitch["panels"], strict=True):
        assert draft.items() <= p.items()
    assert panels[-1]["dialogue"] == ""
    assert panels[1]["suggestion"] == "tr"
    assert len(provider.calls) == 1
    cast = (await client.get(base + "/characters", headers=headers)).json()
    assert cast[0]["name"] == pitch["character"]["name"]
    provider.responses.append({"pitches": [pitch] * 3})
    assert (await client.post(path, headers=headers, json=body)).status_code == 502


@pytest.mark.parametrize("mode", ["off", "edit", "rejected"])
async def test_approval_through_worker_and_http(phase2, monkeypatch, mode):
    client, headers, pid, panels, factory, _, _ = phase2
    monkeypatch.setattr(settings, "image_provider", "openai_compat")
    monkeypatch.setattr(settings, "image_model", "test")
    monkeypatch.setattr(settings, "image_base_url", "http://mock.local/v1")
    monkeypatch.setattr(settings, "image_reference_mode", "off" if mode == "off" else "edit")
    base = f"/api/projects/{pid}"
    character = (
        await client.post(
            base + "/characters",
            headers=headers,
            json={"name": "小橘", "appearance_anchor": "前额三道纹"},
        )
    ).json()
    path = base + "/characters/" + str(character["id"])

    async def upload():
        return (
            await client.post(
                path + "/reference",
                headers=headers,
                files={"file": ("cat.png", picture(), "image/png")},
            )
        ).json()["id"]

    async def approve(asset):
        return await client.put(
            path + "/review", headers=headers, json={"asset_id": asset, "approved": True}
        )

    calls = []

    def receive(req):
        calls.append(req)
        if req.url.path.endswith("edits") and mode == "rejected":
            return httpx.Response(415)
        return httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(picture()).decode()}]}
        )

    provider = OpenAICompatImageProvider(transport=httpx.MockTransport(receive))
    worker = GenerationWorker(factory.kw["bind"], factory, provider)
    first = await upload()
    assert (await submit(client, headers, pid, panels[0], "not-approved")).is_success
    await drain(worker)
    assert calls.pop().url.path == "/v1/images/generations"
    assert (await approve(first)).json()["approved"]
    second = await upload()
    assert not (await client.get(base + "/characters", headers=headers)).json()[0]["approved"]
    assert (await approve(first)).status_code == 409
    assert (await approve(second)).json()["approved"]
    result = await client.post(base + "/generate", headers={**headers, "Idempotency-Key": "batch"})
    assert len(result.json()) == 3
    await drain(worker)
    assert (await submit(client, headers, pid, panels[0], "again", "regenerate")).is_success
    await drain(worker)
    assert len(calls) == 4
    for req in calls:
        if mode == "off":
            assert req.url.path == "/v1/images/generations"
            assert "小橘" in json.loads(req.content)["prompt"]
            continue
        assert req.url.path == "/v1/images/edits"
        parts = BytesParser(policy=default).parsebytes(
            b"Content-Type: " + req.headers["content-type"].encode() + b"\r\n\r\n" + req.content
        )
        files = [p for p in parts.iter_parts() if p.get_filename()]
        assert (
            len(files) == 1 and files[0].get_param("name", header="content-disposition") == "image"
        )
        with Image.open(BytesIO(files[0].get_payload(decode=True))) as im:
            assert im.size == (120, 60) and im.getpixel((60, 30)) == (0, 255, 0)
    jobs = (await client.get(base + "/jobs", headers=headers)).json()
    if mode == "rejected":
        assert all(j["status"] == "failed" and "参考编辑" in j["error"] for j in jobs[1:])
    else:
        assert all(j["status"] == "succeeded" for j in jobs)

"""A carousel preserves the shot order, selected images, and local lettering."""

from io import BytesIO
from zipfile import ZipFile

from PIL import Image
from test_event_story import event_project, shots
from test_phase1_api import account
from test_phase1_api import api as api
from test_phase1_api import owned as owned
from test_phase2 import browser as browser
from test_phase2 import drain

from app.providers.fake_image import FakeImageProvider
from app.worker.main import GenerationWorker


async def test_six_slide_archive_uses_current_order_and_dialogue(owned, browser):
    client, headers, _, _, factory = owned
    base = await event_project(client, headers)
    endpoint = f"{base}/compose/slides"
    assert (await client.post(endpoint, headers=headers)).status_code == 409
    result = await client.post(base + "/generate", headers=headers | {"Idempotency-Key": "slides"})
    assert result.status_code == 200, result.text
    provider = FakeImageProvider()
    await drain(GenerationWorker(factory.kw["bind"], factory, provider))
    assert len(provider.calls) == 6
    assert len(await shots(client, headers, base)) == 6

    async def archive():
        result = await client.post(endpoint, headers=headers)
        assert result.status_code == 200, result.text
        assert result.headers["content-type"] == "application/zip"
        assert result.headers["cache-control"] == "no-store"
        with ZipFile(BytesIO(result.content)) as zipped:
            assert zipped.namelist() == [f"{i:02}.png" for i in range(1, 7)]
            result_bytes = [zipped.read(name) for name in zipped.namelist()]
        for contents in result_bytes:
            with Image.open(BytesIO(contents)) as png:
                assert png.format == "PNG" and png.size == (1080, 1080)
        return result_bytes

    before = await archive()
    assert len(set(before)) == 6
    panels = await shots(client, headers, base)
    # Move a silent shot so its rendering does not depend on auto-bubble parity.
    edit = {
        "expected": [p["id"] for p in panels],
        "operation": "earlier",
        "panel_id": panels[-1]["id"],
    }
    assert (await client.post(base + "/sequence", headers=headers, json=edit)).status_code == 200
    moved = await archive()
    assert moved[:4] == before[:4] and moved[4:] == list(reversed(before[4:]))
    # Only the affected slide changes when a line of dialogue changes. No model call.
    patch = await client.patch(
        f"{base}/panels/{panels[-1]['id']}",
        json={"dialogue": "不吃了，我们走。"},
        headers=headers,
    )
    assert patch.status_code == 200
    after = await archive()
    assert after[:4] == moved[:4] and after[5] == moved[5] and after[4] != moved[4]
    assert len(provider.calls) == 6
    assert (await client.get(base + "/renders/latest", headers=headers)).json() is None
    stranger = await account(client, "stranger@example.test")
    assert (await client.post(endpoint, headers=stranger)).status_code == 404

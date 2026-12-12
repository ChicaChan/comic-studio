"""Phase 2 使用真实 SQLite、mock provider 和真实本地 Chromium 验证闭环。"""

import asyncio
import io
from datetime import timedelta
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import func, select, update
from test_phase1_api import account, create_project
from test_phase1_api import api as api
from test_phase1_api import owned as owned

from app.core.config import settings
from app.engine import layout
from app.engine.bubble import DialogueOverflowError
from app.engine.layout import PanelImage, close_browser, render_page, start_browser
from app.models import Asset, GenerationJob, PageRender, Panel, PanelVersion, User
from app.providers.fake_image import FakeImageProvider
from app.worker.main import (
    STALE_ERROR,
    GenerationWorker,
    claim_next_job,
    utc_now,
)


@pytest.fixture
async def phase2(owned, monkeypatch):
    client, headers, project_id, _text_provider, factory = owned
    monkeypatch.setattr(settings, "image_provider", "mock")
    monkeypatch.setattr(settings, "max_concurrent_jobs", 4)
    async with factory() as db:
        await db.execute(update(User).values(daily_quota=100))
        await db.commit()
        panels = list((await db.scalars(select(Panel).where(Panel.project_id == project_id))).all())
    provider = FakeImageProvider()
    worker = GenerationWorker(factory.kw["bind"], factory, provider)
    return client, headers, project_id, [panel.id for panel in panels], factory, provider, worker


@pytest.fixture
async def browser(monkeypatch, forbid_external_network):
    """保留 socket 禁用夹具，只允许 Playwright 通过本地进程管道控制浏览器。"""
    import os
    import shutil

    executable = os.environ.get("CHROMIUM_EXECUTABLE_PATH") or shutil.which("chromium")
    if not executable:
        cached = list(Path.home().glob(".agent-browser/browsers/chrome-*/chrome"))
        executable = str(cached[0]) if cached else None
    monkeypatch.setattr(settings, "chromium_executable_path", executable)
    await start_browser()
    try:
        yield layout._browser
    finally:
        await close_browser()


async def submit(client, headers, project_id, panel_id, key="single", operation="generate"):
    return await client.post(
        f"/api/projects/{project_id}/panels/{panel_id}/{operation}",
        headers={**headers, "Idempotency-Key": key},
    )


async def drain(worker):
    while await worker.process_one():
        pass


async def test_required_key_and_idempotency_including_concurrent_submissions(phase2):
    client, headers, pid, panels, factory, _provider, _worker = phase2
    response = await client.post(
        f"/api/projects/{pid}/panels/{panels[0]}/generate", headers=headers
    )
    assert response.status_code == 422
    first, second = await asyncio.gather(
        submit(client, headers, pid, panels[0]), submit(client, headers, pid, panels[0])
    )
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["status"] == "queued"
    third = await submit(client, headers, pid, panels[0])
    assert third.json() == first.json()
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(GenerationJob)) == 1
    conflict = await submit(client, headers, pid, panels[1])
    assert conflict.status_code == 409


async def test_two_workers_execute_each_job_exactly_once(phase2):
    client, headers, pid, _panels, factory, _provider, worker = phase2
    response = await client.post(
        f"/api/projects/{pid}/generate", headers={**headers, "Idempotency-Key": "batch"}
    )
    assert response.status_code == 200 and len(response.json()) == 4
    both_entered = asyncio.Event()
    calls = []

    class ConcurrentProvider(FakeImageProvider):
        async def generate(self, prompt, size):
            calls.append(asyncio.current_task().get_name())
            if len(calls) >= 2:
                both_entered.set()
            # 第一次调用必须等第二个 worker 进入，确保有真实执行重叠。
            await asyncio.wait_for(both_entered.wait(), timeout=5)
            return await super().generate(prompt, size)

    provider = ConcurrentProvider()
    workers = [GenerationWorker(worker.db_engine, factory, provider) for _ in range(2)]
    await asyncio.wait_for(asyncio.gather(*(drain(item) for item in workers)), timeout=15)
    async with factory() as db:
        jobs = (await db.scalars(select(GenerationJob).order_by(GenerationJob.id))).all()
        versions = (await db.scalars(select(PanelVersion))).all()
        assert len(jobs) == len(versions) == len(calls) == 4
        assert all(job.status == "succeeded" and job.attempts == 1 for job in jobs)
        assert len({version.panel_id for version in versions}) == 4
        assert all(version.status == "succeeded" for version in versions)
    assert both_entered.is_set()


async def test_e7_startup_recovers_stale_running_row(phase2):
    client, headers, pid, panels, factory, _provider, worker = phase2
    response = await submit(client, headers, pid, panels[0])
    job_id = response.json()["job_id"]
    async with factory() as db:
        await db.execute(
            update(GenerationJob)
            .where(GenerationJob.id == job_id)
            .values(status="running", started_at=utc_now() - timedelta(minutes=11), attempts=1)
        )
        await db.commit()
    # 即使没有排队任务，启动入口也必须先执行恢复。
    worker.request_stop()
    await worker.run()
    async with factory() as db:
        job = await db.get(GenerationJob, job_id)
        assert job.status == "failed" and job.error == STALE_ERROR
        assert job.finished_at is not None and job.attempts == 1
        assert (
            await db.scalar(
                select(func.count())
                .select_from(GenerationJob)
                .where(GenerationJob.status == "running")
            )
            == 0
        )


async def test_two_provider_failures_then_third_claim_fails_with_attempts_two(phase2):
    client, headers, pid, panels, factory, _provider, worker = phase2
    job_id = (await submit(client, headers, pid, panels[0])).json()["job_id"]

    class BrokenProvider(FakeImageProvider):
        async def generate(self, prompt, size):
            self.calls.append(prompt)
            raise RuntimeError(f"模拟失败 {len(self.calls)}")

    provider = BrokenProvider()
    worker.provider = provider
    for expected_attempts in (1, 2):
        assert await worker.process_one()
        async with factory() as db:
            job = await db.get(GenerationJob, job_id)
            assert job.status == "queued" and job.attempts == expected_attempts
    assert await worker.process_one()
    async with factory() as db:
        job = await db.get(GenerationJob, job_id)
        assert job.status == "failed" and job.attempts == 2
        assert "模拟失败 2" in job.error and job.finished_at is not None
        assert await db.scalar(select(func.count()).select_from(PanelVersion)) == 0
    assert len(provider.calls) == 2
    assert (await client.get("/api/usage", headers=headers)).json() == {
        "calls": 2,
        "failures": 1,
        "cost": "unknown",
    }


async def test_sigterm_path_marks_active_job_failed_before_exit(phase2):
    client, headers, pid, panels, factory, _provider, worker = phase2
    job_id = (await submit(client, headers, pid, panels[0])).json()["job_id"]
    entered = asyncio.Event()

    class WaitingProvider(FakeImageProvider):
        async def generate(self, prompt, size):
            entered.set()
            await asyncio.Event().wait()

    worker.provider = WaitingProvider()
    task = asyncio.create_task(worker.run())
    await asyncio.wait_for(entered.wait(), timeout=5)
    worker.request_stop()
    await asyncio.wait_for(task, timeout=5)
    async with factory() as db:
        job = await db.get(GenerationJob, job_id)
        assert job.status == "failed" and job.error == STALE_ERROR
        assert job.finished_at is not None


async def test_quota_second_submission_429_and_idempotent_replay_allowed(phase2):
    client, headers, pid, panels, factory, _provider, _worker = phase2
    async with factory() as db:
        await db.execute(update(User).values(daily_quota=1))
        await db.commit()
    first = await submit(client, headers, pid, panels[0])
    assert first.status_code == 200
    assert (await submit(client, headers, pid, panels[0])).json() == first.json()
    second = await submit(client, headers, pid, panels[1], "second")
    assert second.status_code == 429 and "1" in second.json()["detail"]
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(GenerationJob)) == 1


async def test_simultaneous_submissions_cannot_bypass_daily_quota(phase2):
    client, headers, pid, panels, factory, _provider, _worker = phase2
    async with factory() as db:
        await db.execute(update(User).values(daily_quota=1))
        await db.commit()
    responses = await asyncio.gather(
        submit(client, headers, pid, panels[0], "one"),
        submit(client, headers, pid, panels[1], "two"),
    )
    assert sorted(response.status_code for response in responses) == [200, 429]


async def test_batch_idempotency_atomic_quota_and_skip_successful_panels(phase2):
    client, headers, pid, panels, factory, _provider, worker = phase2
    single = await submit(client, headers, pid, panels[0])
    assert single.status_code == 200
    await worker.process_one()
    async with factory() as db:
        await db.execute(update(User).values(daily_quota=3))
        await db.commit()
    denied = await client.post(
        f"/api/projects/{pid}/generate", headers={**headers, "Idempotency-Key": "batch"}
    )
    assert denied.status_code == 429
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(GenerationJob)) == 1
        await db.execute(update(User).values(daily_quota=4))
        await db.commit()
    first = await client.post(
        f"/api/projects/{pid}/generate", headers={**headers, "Idempotency-Key": "batch"}
    )
    second = await client.post(
        f"/api/projects/{pid}/generate", headers={**headers, "Idempotency-Key": "batch"}
    )
    assert first.status_code == second.status_code == 200
    assert len(first.json()) == 3 and first.json() == second.json()
    await drain(worker)
    empty = await client.post(
        f"/api/projects/{pid}/generate", headers={**headers, "Idempotency-Key": "later"}
    )
    assert empty.json() == []


async def test_editing_visual_fields_redraws_only_that_panel_and_preserves_old_image(phase2):
    client, headers, pid, panels, _factory, provider, worker = phase2
    base = f"/api/projects/{pid}"
    batch = await client.post(f"{base}/generate", headers={**headers, "Idempotency-Key": "first"})
    assert batch.status_code == 200
    await drain(worker)
    before = (await client.get(f"{base}/storyboard", headers=headers)).json()["panels"]
    panel_path = f"{base}/panels/{panels[0]}"

    dialogue = await client.patch(panel_path, headers=headers, json={"dialogue": ""})
    assert dialogue.status_code == 200
    assert dialogue.json()["current_version_id"] == before[0]["current_version_id"]

    changed = await client.patch(
        panel_path,
        headers=headers,
        json={"scene": " 海边旧站台 ", "action": "回头", "expression": "惊喜", "shot": "远景"},
    )
    assert changed.status_code == 200
    assert changed.json()["scene"] == "海边旧站台"
    assert changed.json()["current_version_id"] is None
    assert changed.json()["dialogue"] == ""
    for invalid in ({}, {"scene": None}, {"action": " "}, {"shot": "长" * 101}, {"index": 1}):
        assert (await client.patch(panel_path, headers=headers, json=invalid)).status_code == 422

    old = (await client.get(f"{panel_path}/versions", headers=headers)).json()
    assert [v["id"] for v in old] == [before[0]["current_version_id"]]
    assert (await client.post(f"{base}/compose", headers=headers)).status_code == 409
    refill = await client.post(f"{base}/generate", headers={**headers, "Idempotency-Key": "refill"})
    assert refill.status_code == 200 and len(refill.json()) == 1
    blocked = await client.patch(panel_path, headers=headers, json={"shot": "近景"})
    assert blocked.status_code == 409
    await drain(worker)
    after = (await client.get(f"{base}/storyboard", headers=headers)).json()["panels"]
    assert after[1:] == before[1:]
    assert after[0]["current_version_id"] not in (None, before[0]["current_version_id"])
    assert len(provider.calls) == 5
    versions = (await client.get(f"{panel_path}/versions", headers=headers)).json()
    assert versions[0] == old[0]
    assert "海边旧站台" in versions[1]["prompt"]


async def test_applying_new_inspiration_removes_saved_shot_and_current_image(phase2):
    client, headers, pid, _panels, _factory, _provider, worker = phase2
    base = f"/api/projects/{pid}"
    batch = await client.post(f"{base}/generate", headers={**headers, "Idempotency-Key": "before"})
    assert batch.status_code == 200
    candidate = {
        "title": "新故事",
        "logline": "新开头",
        "style_prompt": "浅蓝",
        "beats": ["起", "承", "转", "合"],
    }
    blocked = await client.post(f"{base}/inspiration/apply", headers=headers, json=candidate)
    assert blocked.status_code == 409
    await drain(worker)
    applied = await client.post(f"{base}/inspiration/apply", headers=headers, json=candidate)
    assert applied.status_code == 200
    for index, panel in enumerate(applied.json()["panels"]):
        assert panel["scene"] == candidate["beats"][index]
        assert panel["current_version_id"] is None
        assert all(not panel[key] for key in ("action", "expression", "shot", "dialogue"))
        old = await client.get(f"{base}/panels/{panel['id']}/versions", headers=headers)
        assert len(old.json()) == 1


async def test_concurrent_limit_applies_to_api_and_atomic_worker_claims(phase2, monkeypatch):
    client, headers, pid, panels, factory, _provider, worker = phase2
    monkeypatch.setattr(settings, "max_concurrent_jobs", 1)
    assert (await submit(client, headers, pid, panels[0], "one")).status_code == 200
    assert (await submit(client, headers, pid, panels[1], "two")).status_code == 200
    first, second = await asyncio.gather(
        claim_next_job(worker.db_engine), claim_next_job(worker.db_engine)
    )
    assert sum(item is not None for item in (first, second)) == 1
    denied = await submit(client, headers, pid, panels[2], "three")
    assert denied.status_code == 429 and "1" in denied.json()["detail"]
    async with factory() as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(GenerationJob)
                .where(GenerationJob.status == "running")
            )
            == 1
        )


async def test_regenerate_only_one_panel_and_select_old_immutable_version(phase2):
    client, headers, pid, panels, factory, provider, worker = phase2
    batch = await client.post(
        f"/api/projects/{pid}/generate", headers={**headers, "Idempotency-Key": "batch"}
    )
    assert batch.status_code == 200
    await drain(worker)
    async with factory() as db:
        before = {
            panel.id: panel.current_version_id for panel in (await db.scalars(select(Panel))).all()
        }
        old_version = await db.get(PanelVersion, before[panels[0]])
        old_snapshot = (old_version.prompt, old_version.asset_id, old_version.status)
    response = await submit(client, headers, pid, panels[0], "redraw", "regenerate")
    assert response.status_code == 200
    await drain(worker)
    async with factory() as db:
        after = {
            panel.id: panel.current_version_id for panel in (await db.scalars(select(Panel))).all()
        }
    assert after[panels[0]] != before[panels[0]]
    assert all(after[panel] == before[panel] for panel in panels[1:])
    versions = await client.get(f"/api/projects/{pid}/panels/{panels[0]}/versions", headers=headers)
    assert len(versions.json()) == 2
    selected = await client.post(
        f"/api/projects/{pid}/panels/{panels[0]}/versions/{before[panels[0]]}/select",
        headers=headers,
    )
    assert selected.status_code == 200
    assert selected.json()["current_version_id"] == before[panels[0]]
    async with factory() as db:
        version = await db.get(PanelVersion, before[panels[0]])
        assert (version.prompt, version.asset_id, version.status) == old_snapshot
    assert len(provider.calls) == 5


@pytest.mark.parametrize(
    "operation",
    ["generate", "regenerate", "versions", "select", "asset", "compose", "jobs", "patch"],
)
async def test_all_generation_resources_hide_other_owners(phase2, operation):
    client, headers, pid, panels, factory, _provider, worker = phase2
    assert (await submit(client, headers, pid, panels[0])).status_code == 200
    await drain(worker)
    stranger = await account(client, "stranger2@example.test")
    async with factory() as db:
        version = await db.scalar(select(PanelVersion))
        version_id, asset_id = version.id, version.asset_id
    base = f"/api/projects/{pid}"
    panel_base = f"{base}/panels/{panels[0]}"
    requests = {
        "generate": ("POST", f"{panel_base}/generate", {}),
        "regenerate": ("POST", f"{panel_base}/regenerate", {}),
        "versions": ("GET", f"{panel_base}/versions", {}),
        "select": ("POST", f"{panel_base}/versions/{version_id}/select", {}),
        "asset": ("GET", f"/api/assets/{asset_id}", {}),
        "compose": ("POST", f"{base}/compose", {}),
        "jobs": ("GET", f"{base}/jobs", {}),
        "patch": ("PATCH", panel_base, {"json": {"dialogue": "越权"}}),
    }
    method, url, kwargs = requests[operation]
    response = await client.request(
        method, url, headers={**stranger, "Idempotency-Key": "attack"}, **kwargs
    )
    assert response.status_code == 404
    assert (await client.get("/api/usage", headers=stranger)).json()["calls"] == 0


async def test_foreign_panel_id_under_owned_project_is_404(phase2):
    client, headers, pid, panels, _factory, _provider, _worker = phase2
    other_project = await create_project(client, headers, "其他项目")
    response = await submit(client, headers, other_project, panels[0])
    assert response.status_code == 404
    assert (await submit(client, headers, pid, 999999)).status_code == 404


async def test_compose_real_png_dialogue_patch_and_asset_download(phase2, browser):
    client, headers, pid, panels, factory, provider, worker = phase2
    assert (await client.post(f"/api/projects/{pid}/compose", headers=headers)).status_code == 409
    response = await client.post(
        f"/api/projects/{pid}/generate", headers={**headers, "Idempotency-Key": "batch"}
    )
    assert response.status_code == 200
    await drain(worker)
    first = await client.post(f"/api/projects/{pid}/compose", headers=headers)
    assert first.status_code == 200
    latest = f"/api/projects/{pid}/renders/latest"
    assert (await client.get(latest, headers=headers)).json() == {
        "asset_id": first.json()["id"],
        "layout": "2x2",
        "bubbles": ["auto"] * 4,
        "vertical": False,
        "overflow": "error",
    }
    assert (await client.get(latest)).status_code == 401
    changed = await client.patch(
        f"/api/projects/{pid}/panels/{panels[0]}",
        headers=headers,
        json={"dialogue": "你好，世界！"},
    )
    assert changed.status_code == 200
    assert (await client.get(latest, headers=headers)).json() is None
    second = await client.post(f"/api/projects/{pid}/compose", headers=headers)
    assert second.status_code == 200 and first.json()["sha256"] != second.json()["sha256"]
    asset_id = second.json()["id"]
    downloaded = await client.get(f"/api/assets/{asset_id}", headers=headers)
    assert downloaded.status_code == 200 and downloaded.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(downloaded.content)) as picture:
        assert picture.size == (1600, 1200) and picture.format == "PNG"
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(PageRender)) == 2
        assert await db.scalar(select(func.count()).select_from(PanelVersion)) == 4
        assert await db.scalar(select(func.count()).select_from(GenerationJob)) == 4
        render = await db.scalar(select(PageRender).where(PageRender.asset_id == asset_id))
        assert render.layout_params["panels"][0]["dialogue"] == "你好，世界！"
        asset = await db.get(Asset, asset_id)
        assert Path(asset.storage_path).read_bytes() == downloaded.content
    assert len(provider.calls) == 4
    assert layout._browser is browser
    assert (await client.get(f"/api/assets/{asset_id}")).status_code == 401


async def test_real_dom_overflow_error_truncate_and_browser_reuse(browser):
    provider = FakeImageProvider()
    data = await provider.generate("占位", (768, 768))
    normal = [PanelImage(data, "今天也要开心！") for _ in range(4)]
    first = await render_page(normal)
    second = await render_page(normal)
    assert first == second
    with Image.open(io.BytesIO(first)) as image:
        assert image.size == (1600, 1200)
    long = [PanelImage(data, "超长中文台词。" * 200), *normal[1:]]
    with pytest.raises(DialogueOverflowError, match="超出容量"):
        await render_page(long)
    truncated = await render_page(long, overflow="truncate")
    assert truncated != first
    vertical = await render_page(normal, vertical=True)
    assert vertical != first
    assert layout._browser is browser


async def test_compose_overflow_api_and_no_unexpected_jobs(phase2, browser):
    client, headers, pid, panels, factory, _provider, worker = phase2
    response = await client.post(
        f"/api/projects/{pid}/generate", headers={**headers, "Idempotency-Key": "batch"}
    )
    assert response.status_code == 200
    await drain(worker)
    patched = await client.patch(
        f"/api/projects/{pid}/panels/{panels[0]}",
        headers=headers,
        json={"dialogue": "长台词" * 300},
    )
    assert patched.status_code == 200
    failed = await client.post(f"/api/projects/{pid}/compose", headers=headers)
    assert failed.status_code == 422
    success = await client.post(f"/api/projects/{pid}/compose?overflow=truncate", headers=headers)
    assert success.status_code == 200
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(GenerationJob)) == 4
        assert await db.scalar(select(func.count()).select_from(PageRender)) == 1


async def test_zero_quota_denies_generation_without_creating_job(phase2):
    client, headers, pid, panels, factory, _provider, _worker = phase2
    async with factory() as db:
        await db.execute(update(User).values(daily_quota=0))
        await db.commit()
    response = await submit(client, headers, pid, panels[0])
    assert response.status_code == 429 and "0" in response.json()["detail"]
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(GenerationJob)) == 0


async def test_reference_edit_and_asset_owner_are_scoped_to_user_not_project_id(phase2):
    client, headers, _pid, _panels, factory, provider, worker = phase2
    project_id = await create_project(client, headers, "第二个项目")
    character = await client.post(
        f"/api/projects/{project_id}/characters",
        headers=headers,
        json={"name": "角色", "appearance_anchor": "红围巾"},
    )
    character_id = character.json()["id"]
    reference = await FakeImageProvider().generate("参考图", (100, 80))
    uploaded = await client.post(
        f"/api/projects/{project_id}/characters/{character_id}/reference",
        headers=headers,
        files={"file": ("reference.png", reference, "image/png")},
    )
    assert uploaded.status_code == 201
    assert (
        await client.put(
            f"/api/projects/{project_id}/characters/{character_id}/review",
            headers=headers,
            json={"asset_id": uploaded.json()["id"], "approved": True},
        )
    ).status_code == 200
    async with factory() as db:
        panel = await db.scalar(select(Panel).where(Panel.project_id == project_id))
    response = await submit(client, headers, project_id, panel.id)
    assert response.status_code == 200
    await drain(worker)
    async with factory() as db:
        job = await db.get(GenerationJob, response.json()["job_id"])
        assert job.status == "succeeded"
        assert job.reference_asset_id == uploaded.json()["id"]
        version = await db.scalar(select(PanelVersion).where(PanelVersion.panel_id == panel.id))
        asset = await db.get(Asset, version.asset_id)
        assert asset.owner_id != project_id
        assert asset.width == asset.height == 768
    assert len(provider.calls) == 1 and provider.calls[0]["kind"] == "edit"
    assert (await client.get(f"/api/assets/{asset.id}", headers=headers)).status_code == 200


async def test_actual_sigterm_process_marks_running_job_failed(phase2, tmp_path):
    """启动真实子进程并发送 SIGTERM，不以直接调用收尾方法替代信号。"""
    import os
    import signal
    import subprocess
    import sys

    client, headers, pid, panels, factory, _provider, worker = phase2
    job_id = (await submit(client, headers, pid, panels[0])).json()["job_id"]
    started = tmp_path / "provider-started"
    script = """
import asyncio
import os
from pathlib import Path
import app.worker.main as worker_module
from app.providers.fake_image import FakeImageProvider

class WaitingProvider(FakeImageProvider):
    async def generate(self, prompt, size):
        Path(os.environ["TEST_STARTED_FILE"]).write_text("已进入 provider")
        await asyncio.Event().wait()

worker_module.get_image_provider = WaitingProvider
asyncio.run(worker_module.main())
"""
    process = subprocess.Popen(
        [sys.executable, "-c", script],
        env={
            **os.environ,
            "DATABASE_URL": str(worker.db_engine.url),
            "IMAGE_PROVIDER": "mock",
            "TEXT_PROVIDER": "mock",
            "TEST_STARTED_FILE": str(started),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        async with asyncio.timeout(10):
            while not started.exists():
                assert process.poll() is None
                await asyncio.sleep(0.02)
        process.send_signal(signal.SIGTERM)
        _stdout, stderr = await asyncio.wait_for(asyncio.to_thread(process.communicate), timeout=10)
        assert process.returncode == 0, stderr
        async with factory() as db:
            job = await db.get(GenerationJob, job_id)
            assert job.status == "failed" and job.error == STALE_ERROR
            assert job.finished_at is not None and job.attempts == 1
    finally:
        if process.poll() is None:
            process.kill()
            await asyncio.to_thread(process.communicate)

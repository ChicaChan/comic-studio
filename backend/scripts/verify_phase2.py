"""独立构造 mock 任务、真实合成图片，并将 E7 恢复证据保留在专用数据库。"""

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

import httpx
from PIL import Image
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.creative import current_panels
from app.core.config import REPOSITORY_ROOT, settings
from app.core.db import make_engine
from app.engine.export import export_project
from app.engine.layout import close_browser, start_browser
from app.models import GenerationJob, Page, Panel, Project, User
from app.providers.fake_image import FakeImageProvider
from app.worker.main import STALE_ERROR, GenerationWorker, utc_now


def forbid_network() -> None:
    """脚本和测试一样阻断 Python 的 DNS、socket 和真实 HTTP 传输。"""

    def blocked(*_args, **_kwargs):
        raise AssertionError("离线验收禁止外部网络调用")

    async def async_blocked(*_args, **_kwargs):
        blocked()

    socket.getaddrinfo = blocked
    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    httpx.HTTPTransport.handle_request = blocked
    httpx.AsyncHTTPTransport.handle_async_request = async_blocked


async def verify(output: Path, browser: str | None) -> None:
    settings.image_provider = "mock"
    settings.text_provider = "mock"
    settings.asset_directory = output / "assets"
    settings.chromium_executable_path = browser
    db_path = output / "verification.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    # 仅在独立数据库执行现有迁移，不修改 Phase 1 的默认业务数据库。
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPOSITORY_ROOT / "backend",
        env={
            **os.environ,
            "DATABASE_URL": db_url,
            "IMAGE_PROVIDER": "mock",
            "TEXT_PROVIDER": "mock",
        },
        capture_output=True,
        text=True,
        check=True,
    )
    forbid_network()
    db_engine = make_engine(db_url)
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    try:
        async with factory() as db:
            user = User(
                email="phase2-demo@example.test", password_hash="禁止登录的验收账号", daily_quota=20
            )
            db.add(user)
            await db.flush()
            project = Project(owner_id=user.id, title="离线四格验收", genre="日常", style="占位图")
            db.add(project)
            await db.flush()
            page = Page(project_id=project.id, index=0, layout="2x2")
            db.add(page)
            await db.flush()
            for index, dialogue in enumerate(
                ["早上好！", "出发去冒险。", "发现一只小猫！", "一起回家吧。"]
            ):
                panel = Panel(
                    project_id=project.id,
                    page_id=page.id,
                    index=index,
                    scene=f"占位场景 {index + 1}",
                    action="站立",
                    expression="开心",
                    shot="中景",
                    dialogue=dialogue,
                )
                db.add(panel)
                await db.flush()
                db.add(
                    GenerationJob(
                        project_id=project.id,
                        panel_id=panel.id,
                        kind="panel",
                        idempotency_key=uuid4().hex,
                        model="mock-image",
                        prompt=f"离线占位图 {index + 1}",
                    )
                )
            project_id = project.id
            await db.commit()
        provider = FakeImageProvider()
        worker = GenerationWorker(db_engine, factory, provider)
        while await worker.process_one():
            pass
        assert len(provider.calls) == 4
        async with factory() as db:
            panels = await current_panels(project_id, db)
            stale = GenerationJob(
                project_id=project_id,
                panel_id=panels[0].id,
                kind="panel",
                idempotency_key=uuid4().hex,
                model="mock-image",
                prompt="仅验证启动恢复，不应调用 provider",
                status="running",
                attempts=1,
                started_at=utc_now() - timedelta(minutes=11),
            )
            db.add(stale)
            await db.commit()
            stale_id = stale.id
        # 调用真实 worker 启动入口，即使停止标记已设置也必须先运行恢复。
        worker.request_stop()
        await worker.run()
        await start_browser()
        async with factory() as db:
            project = await db.get(Project, project_id)
            panels = await current_panels(project_id, db)
            asset = await export_project(db, project, panels)
            image_path = output / "comic-1600x1200.png"
            copyfile(asset.storage_path, image_path)
            with Image.open(image_path) as image:
                assert image.format == "PNG" and image.size == (1600, 1200)
            stale = await db.get(GenerationJob, stale_id)
            assert stale.status == "failed" and stale.error == STALE_ERROR
            report = {
                "png": str(image_path),
                "asset_png": asset.storage_path,
                "size": [1600, 1200],
                "mock_calls": len(provider.calls),
                "database": str(db_path),
                "e7_job_id": stale.id,
                "e7_status": stale.status,
                "e7_error": stale.error,
                "e7_attempts": stale.attempts,
                "e7_finished_at": stale.finished_at.isoformat(),
            }
            (output / "report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        await close_browser()
        await db_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="完全离线的 Phase 2 验收与真实合成")
    parser.add_argument("--output", type=Path, default=REPOSITORY_ROOT / "data/phase2-verification")
    parser.add_argument("--browser", default=settings.chromium_executable_path)
    args = parser.parse_args()
    directory = args.output.resolve() / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    directory.mkdir(parents=True)
    asyncio.run(verify(directory, args.browser))


if __name__ == "__main__":
    main()

"""SQLite 原子任务领取、有限重试、启动恢复及优雅退出。"""

import asyncio
import signal
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import settings
from app.core.db import engine, session_factory
from app.core.image_settings import image_mode, image_model, reference_mode
from app.core.storage import store_png
from app.models import Asset, Character, GenerationJob, Panel, PanelVersion, Project
from app.providers import get_image_provider
from app.providers.base import ImageProvider
from app.providers.openai_compat_image import crop_to_size
from app.providers.reference_sample import REFERENCE_SAMPLE_KIND, sample_prompt

STALE_ERROR = "任务中断，可能因服务重启"


def utc_now() -> datetime:
    """SQLite 使用无时区的 UTC 时间存储。"""
    return datetime.now(UTC).replace(tzinfo=None)


async def recover_stale_jobs(db_engine: AsyncEngine, *, now: datetime | None = None) -> int:
    """启动时将超过十分钟的 running 任务终结，保留其他任务。"""
    cutoff = (now or utc_now()).replace(tzinfo=None) - timedelta(minutes=10)
    async with db_engine.begin() as connection:
        result = await connection.execute(
            update(GenerationJob)
            .where(GenerationJob.status == "running", GenerationJob.started_at < cutoff)
            .values(status="failed", error=STALE_ERROR, finished_at=utc_now())
        )
    return result.rowcount


async def claim_next_job(db_engine: AsyncEngine) -> int | None:
    """写锁内领取任务，同时防止多个 worker 绕过每用户并发上限。"""
    async with db_engine.connect() as connection:
        await connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            result = await connection.execute(
                text(
                    "UPDATE generation_job SET status='running', started_at=CURRENT_TIMESTAMP "
                    "WHERE id=(SELECT queued.id FROM generation_job AS queued "
                    "JOIN project AS owner_project ON owner_project.id=queued.project_id "
                    "WHERE queued.status='queued' AND "
                    "(SELECT COUNT(*) FROM generation_job AS active "
                    "JOIN project AS active_project ON active_project.id=active.project_id "
                    "WHERE active.status='running' "
                    "AND active_project.owner_id=owner_project.owner_id) < :limit "
                    "ORDER BY queued.created_at, queued.id LIMIT 1) "
                    "AND status='queued' RETURNING id"
                ),
                {"limit": settings.max_concurrent_jobs},
            )
            job_id = result.scalar_one_or_none()
            await connection.commit()
            return job_id
        except BaseException:
            await connection.rollback()
            raise


class GenerationWorker:
    """一个实例只执行一项当前任务，取消时先持久化失败结果。"""

    def __init__(
        self,
        db_engine: AsyncEngine = engine,
        factory: async_sessionmaker = session_factory,
        provider: ImageProvider | None = None,
    ):
        self.db_engine = db_engine
        self.factory = factory
        self.provider = provider or get_image_provider()
        self.stop_event = asyncio.Event()
        self.current_job_id: int | None = None
        self._active_task: asyncio.Task | None = None

    async def _fail_or_retry(self, job_id: int, error: str, *, interrupted: bool = False) -> None:
        async with self.factory() as db:
            job = await db.get(GenerationJob, job_id)
            if job is None or job.status != "running":
                return
            # attempts 在调用前已增加，两次失败后仍保留最后错误供第三次领取终结。
            job.error = error[:2000]
            job.status = "failed" if interrupted else "queued"
            job.finished_at = utc_now() if interrupted else None
            await db.commit()

    @staticmethod
    def _safe_error(error: Exception) -> str:
        """保留最后错误原因，并去除配置中的服务密钥。"""
        message = f"{type(error).__name__}: {error}"
        for secret in (settings.image_api_key, settings.text_api_key, settings.secret_key):
            value = secret.get_secret_value()
            if value:
                message = message.replace(value, "[已隐藏]")
        return message[:2000]

    async def _execute(self, job_id: int) -> None:
        asset: Asset | None = None
        committed = False
        is_sample = False
        try:
            async with self.factory() as db:
                job = await db.get(GenerationJob, job_id)
                is_sample = job.kind == REFERENCE_SAMPLE_KIND
                if job.attempts >= (1 if is_sample else 2):
                    job.status = "failed"
                    job.finished_at = utc_now()
                    job.error = job.error or (
                        "样片已尝试一次，请手动重试" if is_sample else "已达到两次调用上限"
                    )
                    await db.commit()
                    return
                # 先写入尝试次数，崩溃也不能抹掉已经开始的调用。
                job.attempts += 1
                job.error = None
                await db.commit()
                project = await db.get(Project, job.project_id)
                owner_id = project.owner_id
                prompt, model = job.prompt, job.model
                project_id, panel_id = job.project_id, job.panel_id
                reference_id = job.reference_asset_id
                if is_sample and (
                    project.format != "event_story"
                    or reference_id is not None
                    or reference_mode() != "edit"
                    or model != image_model()
                ):
                    job.status = "failed"
                    job.error = "图片服务未启用参考编辑，请核对配置后重新提交。"
                    job.finished_at = utc_now()
                    job.attempts -= 1
                    await db.commit()
                    return
                if is_sample:
                    panel = await db.get(Panel, panel_id)
                    characters = list(
                        await db.scalars(
                            select(Character)
                            .where(Character.project_id == project_id)
                            .order_by(Character.id)
                        )
                    )
                    if (
                        panel is None
                        or panel_id not in (project.shot_order or [])
                        or not characters
                        or any(character.approved for character in characters)
                        or sample_prompt(project, panel, characters) != prompt
                    ):
                        job.status = "failed"
                        job.error = "镜头、角色或画风已变化，未调用图片服务。请重新选择样片。"
                        job.finished_at = utc_now()
                        job.attempts -= 1
                        await db.commit()
                        return
                if project.format == "event_story" and not is_sample:
                    # A persisted demo job must not run as a live text-only job
                    # after a configuration change or worker restart.
                    mode = image_mode()
                    if model != image_model() or (
                        mode != "demo" and (reference_id is None or reference_mode() != "edit")
                    ):
                        job.status = "failed"
                        job.error = "事件出图配置已变化，请核对主参考和图片服务后重新提交。"
                        job.finished_at = utc_now()
                        job.attempts -= 1
                        await db.commit()
                        return
                reference = None
                if reference_id is not None:
                    reference = await db.scalar(
                        select(Asset).where(Asset.id == reference_id, Asset.owner_id == owner_id)
                    )
                    if reference is None:
                        raise ValueError("参考图资产不存在")
                    reference_data = Path(reference.storage_path).read_bytes()
            if reference is None:
                data = await self.provider.generate(prompt, (768, 768))
            else:
                if settings.image_provider != "mock" and settings.image_reference_mode != "edit":
                    await self._fail_or_retry(
                        job_id, "参考图模式已关闭，请重新提交任务。", interrupted=True
                    )
                    return
                try:
                    data = await self.provider.edit(prompt, reference_data, [])
                except httpx.HTTPStatusError as error:
                    if error.response.status_code not in (400, 404, 405, 415, 422, 501):
                        raise
                    await self._fail_or_retry(
                        job_id,
                        (
                            "图像服务拒绝参考编辑。事件故事不会改用纯文字，请检查服务后重试。"
                            if project.format == "event_story"
                            else "图像服务拒绝参考编辑，请检查服务能力或撤销批准后用文字重绘。"
                        ),
                        interrupted=True,
                    )
                    return
            # 即使是自定义 provider，也必须通过真实图像验证及统一裁切。
            data = crop_to_size(data, (768, 768))
            asset = store_png(data, owner_id, "reference" if is_sample else "panel")
            async with self.factory() as db:
                job = await db.get(GenerationJob, job_id)
                if job.status != "running":
                    return
                db.add(asset)
                await db.flush()
                if is_sample:
                    job.candidate_asset_id = asset.id
                    job.status = "succeeded"
                    job.finished_at = utc_now()
                    await db.commit()
                    committed = True
                    return
                version = PanelVersion(
                    project_id=project_id,
                    panel_id=panel_id,
                    asset_id=asset.id,
                    model=model,
                    prompt=prompt,
                    reference_asset_id=reference_id,
                    status="succeeded",
                )
                db.add(version)
                await db.flush()
                await db.execute(
                    update(Panel).where(Panel.id == panel_id).values(current_version_id=version.id)
                )
                job.status = "succeeded"
                job.finished_at = utc_now()
                await db.commit()
                committed = True
        except asyncio.CancelledError:
            await self._fail_or_retry(job_id, STALE_ERROR, interrupted=True)
            raise
        except Exception as error:
            await self._fail_or_retry(job_id, self._safe_error(error), interrupted=is_sample)
        finally:
            if asset is not None and not committed:
                Path(asset.storage_path).unlink(missing_ok=True)

    async def process_one(self) -> bool:
        if self.stop_event.is_set():
            return False
        job_id = await claim_next_job(self.db_engine)
        if job_id is None:
            return False
        self.current_job_id = job_id
        self._active_task = asyncio.create_task(self._execute(job_id))
        if self.stop_event.is_set():
            self._active_task.cancel()
        try:
            await self._active_task
        except asyncio.CancelledError:
            # 取消可能发生在协程首次运行前，因此领取者也负责一次失败收尾。
            await self._fail_or_retry(job_id, STALE_ERROR, interrupted=True)
            if not self.stop_event.is_set():
                raise
        finally:
            self._active_task = None
            self.current_job_id = None
        return True

    async def run(self, *, idle_delay: float = 0.1) -> None:
        await recover_stale_jobs(self.db_engine)
        while not self.stop_event.is_set():
            if not await self.process_one():
                try:
                    await asyncio.wait_for(self.stop_event.wait(), timeout=idle_delay)
                except TimeoutError:
                    pass

    def request_stop(self) -> None:
        """SIGTERM 立即取消 provider 等待，写失败后退出主循环。"""
        self.stop_event.set()
        if self._active_task is not None:
            self._active_task.cancel()


async def main() -> None:
    worker = GenerationWorker()
    loop = asyncio.get_running_loop()
    for name in ("SIGTERM", "SIGINT"):
        loop.add_signal_handler(getattr(signal, name), worker.request_stop)
    try:
        await worker.run()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

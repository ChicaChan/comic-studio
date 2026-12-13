"""应用生命周期、存活探针与后端创作接口。"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import (
    auth,
    characters,
    creative,
    events,
    generation,
    projects,
    reference_samples,
    updates,
)
from app.core.config import settings
from app.core.db import engine
from app.core.image_settings import image_mode, reference_mode
from app.engine.layout import close_browser, ensure_browser

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """启动只检查数据库；可选浏览器预热失败不影响 API 服务。"""
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        logger.info("数据库初始化检查通过")
        if settings.render_prewarm_browser:
            try:
                await ensure_browser()
            except Exception as exc:
                logger.warning("浏览器预热失败，首次渲染时将重试：%s", exc)
        logger.info("API 服务启动完成")
        yield
    finally:
        await close_browser()


app = FastAPI(
    title="comic-studio", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
)
app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(characters.router)
app.include_router(creative.router)
app.include_router(events.router)
app.include_router(generation.router)
app.include_router(reference_samples.router)
app.include_router(updates.router)


@app.middleware("http")
async def update_maintenance(request: Request, call_next):
    if (
        request.method not in {"GET", "HEAD", "OPTIONS"}
        and request.url.path not in {"/api/auth/login", "/api/studio/updates"}
        and updates.maintenance()
    ):
        return JSONResponse({"detail": "工坊正在更新，暂时停止写入和新出图"}, status_code=503)
    return await call_next(request)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    """不访问模型或数据库的进程存活检查。"""
    return {"status": "ok"}


@app.get("/api/studio/capabilities")
async def studio_capabilities() -> dict[str, str]:
    """只公开演示开关，不向客户端提供凭证、URL 或模型信息。"""
    return {
        "reference": reference_mode(),
        "text": "demo" if settings.text_provider == "mock" else "provider",
        "images": image_mode(),
    }

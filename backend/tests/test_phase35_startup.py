"""启动解耦测试只模拟 Playwright 边界，不依赖浏览器安装或真实模型服务。"""

import asyncio
import logging
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import ASGITransport, AsyncClient
from playwright.async_api import Error as PlaywrightError

from app import main
from app.core.config import Settings, settings
from app.core.db import make_engine
from app.engine import layout
from app.engine.layout import PanelImage


@pytest.fixture(autouse=True)
async def isolated_browser(monkeypatch, tmp_path):
    """清除浏览器环境配置，每项测试独立使用临时数据库和浏览器单例。"""
    for name in list(os.environ):
        if name.startswith(("PLAYWRIGHT_", "CHROMIUM_")) or name in (
            "LD_LIBRARY_PATH",
            "RENDER_PREWARM_BROWSER",
        ):
            monkeypatch.delenv(name)
    monkeypatch.setattr(settings, "render_prewarm_browser", False)
    monkeypatch.setattr(settings, "chromium_executable_path", None)
    monkeypatch.setattr(layout, "_browser", None)
    monkeypatch.setattr(layout, "_playwright", None)
    monkeypatch.setattr(layout, "_browser_lock", asyncio.Lock())
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path / 'startup.db'}")
    monkeypatch.setattr(main, "engine", engine)
    try:
        yield
    finally:
        await layout.close_browser()
        await engine.dispose()


@pytest.fixture
def mocked_playwright(monkeypatch):
    """模拟浏览器及截图边界，保留真实模板和懒加载控制流程。"""
    page = SimpleNamespace(
        set_content=AsyncMock(),
        evaluate=AsyncMock(),
        locator=Mock(return_value=SimpleNamespace(evaluate_all=AsyncMock())),
        screenshot=AsyncMock(return_value=b"mock-png"),
    )
    context = SimpleNamespace(
        route=AsyncMock(), new_page=AsyncMock(return_value=page), close=AsyncMock()
    )
    browser = SimpleNamespace(new_context=AsyncMock(return_value=context), close=AsyncMock())
    playwright = SimpleNamespace(
        chromium=SimpleNamespace(launch=AsyncMock(return_value=browser)), stop=AsyncMock()
    )
    start = AsyncMock(return_value=playwright)
    factory = Mock(return_value=SimpleNamespace(start=start))
    monkeypatch.setattr(layout, "async_playwright", factory)
    monkeypatch.setattr(layout, "check_bubbles", AsyncMock())
    return SimpleNamespace(
        factory=factory,
        start=start,
        playwright=playwright,
        launch=playwright.chromium.launch,
        browser=browser,
        context=context,
        page=page,
    )


def test_prewarm_defaults_to_false():
    assert Settings(_env_file=None).render_prewarm_browser is False


async def test_healthz_with_lifespan_never_launches_browser(mocked_playwright):
    """执行完整启动、探活、关闭，证明没有环境配置时也完全不创建浏览器。"""
    async with main.app.router.lifespan_context(main.app):
        assert layout._browser is None
        async with AsyncClient(
            transport=ASGITransport(app=main.app), base_url="http://test"
        ) as client:
            response = await client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert layout._browser is None
    mocked_playwright.factory.assert_not_called()
    mocked_playwright.browser.close.assert_not_awaited()
    mocked_playwright.playwright.stop.assert_not_awaited()


async def test_first_render_launches_and_second_reuses_browser(mocked_playwright):
    """启动后仍为空，首次渲染创建，第二次复用，关闭时释放单例。"""
    panels = [PanelImage(b"image", "台词") for _ in range(4)]
    async with main.app.router.lifespan_context(main.app):
        assert layout._browser is None
        assert await layout.render_page(panels) == b"mock-png"
        first_browser = layout._browser
        assert first_browser is mocked_playwright.browser
        assert await layout.render_page(panels) == b"mock-png"
        assert layout._browser is first_browser
        mocked_playwright.launch.assert_awaited_once()
        assert mocked_playwright.browser.new_context.await_count == 2
        assert mocked_playwright.context.close.await_count == 2
    assert layout._browser is None
    assert layout._playwright is None
    mocked_playwright.browser.close.assert_awaited_once()
    mocked_playwright.playwright.stop.assert_awaited_once()


async def test_concurrent_first_use_only_launches_once(mocked_playwright):
    """让首次启动主动让出执行权，确保其他调用实际经过启动锁等待。"""
    async def delayed_launch(**_kwargs):
        await asyncio.sleep(0)
        return mocked_playwright.browser

    mocked_playwright.launch.side_effect = delayed_launch
    browsers = await asyncio.gather(*(layout.ensure_browser() for _ in range(10)))
    assert all(browser is mocked_playwright.browser for browser in browsers)
    mocked_playwright.start.assert_awaited_once()
    mocked_playwright.launch.assert_awaited_once()


@pytest.mark.parametrize(
    "message",
    [
        "error while loading shared libraries: libatk-1.0.so.0",
        "libatk-1.0.so.0: cannot open shared object file",
        "Host system is missing dependencies to run browsers.",
        "Missing libraries: libatk-1.0.so.0",
    ],
)
async def test_shared_library_error_is_diagnostic_and_retryable(mocked_playwright, message):
    """失败释放 Playwright，并保留原始原因；修复环境后允许再次启动。"""
    error = PlaywrightError(message)
    mocked_playwright.launch.side_effect = error
    panels = [PanelImage(b"image", "台词") for _ in range(4)]
    with pytest.raises(RuntimeError, match="系统依赖") as raised:
        await layout.render_page(panels)
    assert "playwright install-deps chromium" in str(raised.value)
    assert "Docker" in str(raised.value)
    assert message in str(raised.value)
    assert raised.value.__cause__ is error
    assert layout._browser is None
    assert layout._playwright is None
    mocked_playwright.playwright.stop.assert_awaited_once()
    mocked_playwright.launch.side_effect = None
    assert await layout.render_page(panels) == b"mock-png"
    assert layout._browser is mocked_playwright.browser


async def test_unrelated_launch_error_keeps_original_cause(mocked_playwright):
    error = PlaywrightError("Executable doesn't exist")
    mocked_playwright.launch.side_effect = error
    with pytest.raises(PlaywrightError) as raised:
        await layout.ensure_browser()
    assert raised.value is error
    assert layout._browser is None
    assert layout._playwright is None
    mocked_playwright.playwright.stop.assert_awaited_once()


async def test_failed_prewarm_logs_warning_and_healthz_stays_available(
    monkeypatch, mocked_playwright, caplog
):
    """从环境读取预热开关，模拟真实 launch 失败，验证生命周期仍然可用。"""
    monkeypatch.setenv("RENDER_PREWARM_BROWSER", "true")
    config = Settings(_env_file=None)
    assert config.render_prewarm_browser is True
    monkeypatch.setattr(settings, "render_prewarm_browser", config.render_prewarm_browser)
    mocked_playwright.launch.side_effect = PlaywrightError(
        "error while loading shared libraries: libatk-1.0.so.0"
    )
    with caplog.at_level(logging.WARNING, logger="app.main"):
        async with main.app.router.lifespan_context(main.app):
            async with AsyncClient(
                transport=ASGITransport(app=main.app), base_url="http://test"
            ) as client:
                response = await client.get("/healthz")
            assert response.status_code == 200
            assert response.json() == {"status": "ok"}
            assert layout._browser is None
    mocked_playwright.launch.assert_awaited_once()
    assert any(
        record.levelno == logging.WARNING
        and "浏览器预热失败" in record.message
        and "系统依赖" in record.message
        for record in caplog.records
    )

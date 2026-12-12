"""以本地数据和浏览器排版确定性合成四格，禁止任何外部请求。"""

import asyncio
import base64
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.async_api import Browser, Playwright, async_playwright
from playwright.async_api import Error as PlaywrightError

from app.core.config import settings
from app.core.project_formats import CANVAS, Bubble, Layout
from app.engine.bubble import check_bubbles

_browser: Browser | None = None
_playwright: Playwright | None = None
_browser_lock = asyncio.Lock()
_templates = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html"]),
)


@dataclass(frozen=True)
class PanelImage:
    image: bytes
    dialogue: str
    bubble: Bubble = "tl"
    reply: str = ""

    def balloons(self):
        lines = [s.strip() for s in (self.dialogue, self.reply) if s.strip()]
        corners = [self.bubble]
        if len(lines) == 2:
            corners = ["tl", "br"] if self.bubble.endswith("l") else ["tr", "bl"]
        return [
            {"line": line, "corner": corner, "loud": line.endswith(("！", "!"))}
            for line, corner in zip(lines, corners, strict=False)
        ]


async def start_browser() -> Browser:
    """供懒加载或预热调用，在锁内创建进程级 Chromium 单例。"""
    global _browser, _playwright
    async with _browser_lock:
        if _browser is None:
            _playwright = await async_playwright().start()
            try:
                _browser = await _playwright.chromium.launch(
                    executable_path=settings.chromium_executable_path,
                    headless=True,
                    args=[
                        "--no-sandbox",
                        "--disable-background-networking",
                        "--disable-component-update",
                        "--disable-default-apps",
                        "--disable-sync",
                        "--no-first-run",
                        "--host-resolver-rules=MAP * ~NOTFOUND",
                    ],
                )
            except BaseException as exc:
                await _playwright.stop()
                _playwright = None
                if isinstance(exc, PlaywrightError) and any(
                    marker in str(exc).lower()
                    for marker in (
                        "error while loading shared libraries",
                        "cannot open shared object file",
                        "host system is missing dependencies",
                        "missing libraries",
                    )
                ):
                    raise RuntimeError(
                        "Chromium 启动失败：缺少系统依赖，请执行 "
                        "playwright install-deps chromium 或使用 Docker。"
                        f"原始错误：{exc}"
                    ) from exc
                raise
        return _browser


async def ensure_browser() -> Browser:
    """首次渲染时启动浏览器，后续复用；启动函数中的锁防止并发重复创建。"""
    if _browser is not None:
        return _browser
    return await start_browser()


async def close_browser() -> None:
    """应用关闭时释放单例及管道连接。"""
    global _browser, _playwright
    async with _browser_lock:
        try:
            if _browser is not None:
                await _browser.close()
        finally:
            _browser = None
            if _playwright is not None:
                await _playwright.stop()
                _playwright = None


async def render_page(
    panels: list[PanelImage],
    *,
    overflow: Literal["error", "truncate"] = "error",
    vertical: bool = False,
    layout: Layout = "2x2",
    title: str = "",
) -> bytes:
    """将四张图和当前台词截图为所选版式的 PNG。"""
    if len(panels) != 4:
        raise ValueError("合成必须提供恰好四格")
    browser = await ensure_browser()
    width, height = CANVAS[layout]
    context = await browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1,
        service_workers="block",
        offline=True,
        locale="zh-CN",
    )
    try:
        # 数据 URI 内嵌全部图片，额外阻断页面产生的任何请求。
        await context.route("**/*", lambda route: route.abort())
        page = await context.new_page()
        html = _templates.get_template("page.html").render(
            panels=[
                {
                    "image": base64.b64encode(panel.image).decode("ascii"),
                    "balloons": panel.balloons(),
                }
                for panel in panels
            ],
            vertical=vertical,
            layout=layout,
            title=title,
        )
        await page.set_content(html, wait_until="load")
        await page.evaluate("document.fonts.ready")
        await page.locator("img").evaluate_all(
            "images => Promise.all(images.map(image => image.decode()))"
        )
        if layout == "mobile" and await page.locator("header b").evaluate(
            "el=>el.scrollWidth>el.clientWidth+2 || el.scrollHeight>180"
        ):
            from app.engine.bubble import DialogueOverflowError

            raise DialogueOverflowError("标题过长，请缩短项目标题或选择无标题画幅")
        await check_bubbles(page, overflow)
        return await page.screenshot(type="png", animations="disabled", full_page=False)
    finally:
        await context.close()

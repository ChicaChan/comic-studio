"""Verify the four-step UI against a disposable backend, worker and mock providers.

Run with the backend's Python environment. Set COMIC_SMOKE_ORIGIN for a non-default
local frontend, CHROMIUM_EXECUTABLE_PATH if needed, and COMIC_SMOKE_OUTPUT to save
screenshots. Do not point this at a production server.
"""

import io
import os
import re
from pathlib import Path
from uuid import uuid4

from PIL import Image
from playwright.sync_api import expect, sync_playwright


def main():
    origin = os.environ.get("COMIC_SMOKE_ORIGIN", "http://127.0.0.1:5173")
    email = f"comic-smoke-{uuid4().hex[:8]}@example.test"
    password = uuid4().hex
    output = os.environ.get("COMIC_SMOKE_OUTPUT")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_EXECUTABLE_PATH"),
            args=["--no-sandbox"],
        )
        page = browser.new_page(viewport={"width": 1280, "height": 900}, accept_downloads=True)
        page.set_default_timeout(15_000)
        page.goto(origin)
        page.get_by_role("button", name="不登录，先看成品示例").click()
        expect(page.get_by_role("dialog")).to_be_visible()
        expect(page.get_by_role("dialog").locator("img")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)
        page.get_by_role("tab", name="注册").click()
        page.get_by_label("邮箱").fill(email)
        page.get_by_label("密码").fill(password)
        page.get_by_role("button", name="注册账号").click()
        expect(page.get_by_text("注册成功", exact=False)).to_be_visible()
        page.get_by_label("密码").fill(password)
        page.get_by_role("button", name="登录，开始创作").click()
        expect(page.get_by_text("演示模式", exact=True)).to_be_visible()
        if output:
            Path(output).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(output) / "漫画工坊-首页-桌面.png"))
        page.get_by_role("button", name="开始创作").click()
        page.get_by_role("button", name="自己写").click()
        page.get_by_role("button", name="填入示例").click()
        expect(page.get_by_label("故事灵感")).not_to_have_value("")
        page.get_by_label("故事灵感").fill("一只猫在雨夜买了一张去海边的车票。")
        page.get_by_role("radio", name=re.compile("黑白漫画")).check()
        if output:
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth") <= 390
            page.screenshot(path=str(Path(output) / "漫画工坊-快速创建-手机.png"))
            page.set_viewport_size({"width": 1280, "height": 900})
        page.get_by_role("button", name="创建项目", exact=True).click()
        expect(page.locator("h1")).to_have_text("一只猫在雨夜买了一张去海边的车票")
        expect(page.locator(".studio-origin-idea p")).to_have_text("一只猫在雨夜买了一张去海边的车票。")
        steps = page.get_by_role("navigation", name="创作流程")
        expect(steps.locator('[aria-current="step"]')).to_contain_text("灵感")
        if output:
            Path(output).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(output) / "工作台-灵感-桌面.png"))
        page.get_by_role("button", name="生成灵感").click()
        expect(page.get_by_role("button", name="用这个")).to_have_count(3)
        page.get_by_role("button", name="用这个").first.click()
        expect(steps.locator('[aria-current="step"]')).to_contain_text("分镜")
        expect(page.locator(".workspace-title p")).to_contain_text("黑白漫画")
        page.get_by_role("button", name="生成分镜", exact=True).click()
        scene = page.get_by_role("textbox", name="第 1 格场景")
        expect(scene).to_be_editable()
        scene.fill("傍晚海边，一只猫拿着车票站在铁轨旁。")
        # Switching stages must not discard a draft or allow generation.
        steps.get_by_role("button", name=re.compile("出图")).click()
        expect(page.get_by_text("有 1 格未保存", exact=False)).to_be_visible()
        expect(page.get_by_role("button", name="绘制四格")).to_be_disabled()
        page.get_by_role("button", name="回到分镜", exact=True).first.click()
        expect(scene).to_have_value("傍晚海边，一只猫拿着车票站在铁轨旁。")
        page.get_by_role("button", name="保存这一格").first.click()
        expect(page.get_by_text("这格分镜已保存。", exact=False)).to_be_visible()
        if output:
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth") <= 390
            page.screenshot(path=str(Path(output) / "工作台-分镜-手机.png"))
            page.set_viewport_size({"width": 1280, "height": 900})
        page.get_by_role("button", name=re.compile("确认分镜")).click()
        page.get_by_role("button", name="绘制四格").click()
        expect(steps.get_by_role("button", name=re.compile("出图"))).to_contain_text(
            "4 / 4 格就绪", timeout=65_000
        )
        token = page.evaluate("localStorage.getItem('comic-studio-token')")
        project_id = re.search(r"/p/(\d+)", page.url).group(1)
        headers = {"Authorization": f"Bearer {token}"}
        job_url = f"{origin}/api/projects/{project_id}/jobs"
        assert len(page.request.get(job_url, headers=headers).json()) == 4
        if output:
            page.screenshot(path=str(Path(output) / "工作台-出图-桌面.png"))
        steps.get_by_role("button", name=re.compile("分镜")).click()
        page.get_by_role("textbox", name="第 1 格台词").fill("车还没到，海风先来了。")
        page.get_by_role("button", name="保存这一格").first.click()
        expect(page.get_by_text("只修改台词不会重绘底图", exact=False)).to_be_visible()
        assert len(page.request.get(job_url, headers=headers).json()) == 4
        steps.get_by_role("button", name=re.compile("导出")).click()
        page.get_by_role("button", name=re.compile("经典四格")).click()
        page.get_by_role("button", name="合成整页").click()
        expect(page.get_by_role("heading", name="页面已合成")).to_be_visible(timeout=45_000)
        with page.expect_download() as download_info:
            page.get_by_role("button", name=re.compile("下载 PNG")).click()
        download = download_info.value
        assert download.suggested_filename.endswith(".png")
        with Image.open(io.BytesIO(Path(download.path()).read_bytes())) as img:
            assert img.size == (1600, 1200) and img.format == "PNG"
        page.reload()
        expect(steps.locator('[aria-current="step"]')).to_contain_text("导出")
        expect(page.get_by_role("heading", name="页面已合成")).to_be_visible()
        assert len(page.request.get(job_url, headers=headers).json()) == 4
        browser.close()
    print("PASS: project, four stages, draft, queue, dialogue edit, PNG, resume")


if __name__ == "__main__":
    main()

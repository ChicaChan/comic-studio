"""Exercise the production preview with fresh demo data. Run after preview-v3.sh."""

import os
from pathlib import Path
from uuid import uuid4

from PIL import Image
from playwright.sync_api import expect, sync_playwright

out = Path(os.environ.get("COMIC_SMOKE_OUTPUT", "data/evidence"))
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.environ.get(
            "CHROMIUM_EXECUTABLE_PATH", str(Path("data/tools/chromium").resolve())
        ),
        args=["--no-sandbox"],
    )
    page = browser.new_page(
        viewport={"width": 1440, "height": 1024}, accept_downloads=True
    )
    page.set_default_timeout(16000)
    errors = []
    calls = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "response",
        lambda r: calls.append(r.url) if r.url.endswith("/studio/pitches") else None,
    )
    page.goto("http://127.0.0.1:4173")

    def click(name):
        page.get_by_role("button", name=name).first.click()

    page.get_by_role("tab", name="注册").click()
    page.get_by_label("邮箱").fill("reader-" + uuid4().hex[:6] + "@example.test")
    pwd = uuid4().hex
    page.get_by_label("密码").fill(pwd)
    click("注册账号")
    expect(page.get_by_text("注册成功", exact=False)).to_be_visible()
    page.get_by_label("密码").fill(pwd)
    click("登录，开始创作")
    click("开始创作")
    expect(page.locator(".pitch")).to_have_count(3)
    assert len(calls) == 1
    page.screenshot(path=out / "01-start.png")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    page.screenshot(path=out / "01-mobile.png")
    page.set_viewport_size({"width": 1440, "height": 1024})
    click("换一批")
    expect(page.locator(".pitch").first).to_contain_text("周一加载中")
    click("日常")
    expect(page.locator(".pitch").first).to_contain_text("盒适")
    click("脑洞")
    expect(page.locator(".pitch").first).to_contain_text("最后一条")
    click("用这篇开画")
    expect(page.get_by_label("第 4 格台词")).to_have_value("")
    assert len(calls) == 4
    page.get_by_label("第 1 格台词").fill("睡前只刷一条。")
    click("保存这一格")
    expect(page.get_by_text("这格分镜已保存", exact=False)).to_be_visible()
    click("关闭操作提示")
    page.screenshot(path=out / "02-storyboard.png", full_page=True)
    click("确认分镜")
    click("绘制四格")
    expect(page.locator(".studio-steps")).to_contain_text("4 / 4 格就绪", timeout=45000)
    expect(page.get_by_role("button", name="重绘这一格")).to_have_count(4)
    click("重绘这一格")
    expect(page.get_by_text("单格任务已提交", exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="去合成导出")).to_be_enabled(timeout=30000)
    click("去合成导出")
    expect(page.get_by_role("button", name="手机 3:4")).to_have_attribute(
        "aria-pressed", "true"
    )
    position = page.get_by_label("第 2 格气泡")
    expect(position).to_have_value("auto")
    position.select_option("br")
    expect(page.locator(".position-preview img")).to_have_count(4)
    page.evaluate("document.fonts.ready")
    page.screenshot(path=out / "02-workspace.png", full_page=True)

    def export(name, size):
        click("合成整页")
        expect(page.locator(".compose-preview img")).to_be_visible(timeout=45000)
        with page.expect_download() as download:
            click("下载 PNG")
        dest = out / name
        download.value.save_as(dest)
        with Image.open(dest) as im:
            assert im.format == "PNG" and im.size == size
            im.verify()

    export("03-sample.png", (1080, 1440))
    mobile = browser.new_page(viewport={"width": 390, "height": 520})
    mobile.goto((out / "03-sample.png").resolve().as_uri())
    mobile.screenshot(path=out / "03-phone-check.png")
    mobile.close()
    page.reload()
    expect(page.locator(".compose-preview img")).to_be_visible()
    expect(position).to_have_value("br")
    click("放大末格")
    export("04-focus.png", (1600, 1500))
    click("纵向条漫")
    expect(page.locator(".compose-preview img")).to_have_count(0)
    export("04-strip.png", (888, 3444))
    assert not errors, errors
    browser.close()
    print(
        "PASS • zero-input, batch, tone, storyboard edit, single redraw, placement, "
        "mobile / focus / strip PNG, resume"
    )

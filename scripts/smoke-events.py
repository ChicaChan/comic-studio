"""Exercise the production preview with fresh demo data. Run after preview-v3.sh."""

import os
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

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
    page = browser.new_page(viewport={"width": 1440, "height": 1024}, accept_downloads=True)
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
    click("从真实事件开始")
    expect(page.locator(".event-grid nav button")).to_have_count(5)
    expect(page.locator(".event-grid article")).to_contain_text("60 厘米")
    page.screenshot(path=out / "01-events.png")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    page.screenshot(path=out / "01-events-mobile.png")
    click("用这件事拆分镜")
    rows = page.locator(".shot-list > li")
    expect(rows).to_have_count(6)
    expect(rows.first).to_contain_text("拇指")
    assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
    page.screenshot(path=out / "02-mobile.png", full_page=True)
    page.set_viewport_size({"width": 1280, "height": 960})
    page.screenshot(path=out / "02-story.png", full_page=True)
    click("在后面加一镜")
    expect(rows).to_have_count(7)
    expect(rows.nth(1)).to_contain_text("停下动作")
    rows.nth(1).get_by_text("↓ 后移").click()
    expect(rows.nth(2)).to_contain_text("停下动作")
    page.once("dialog", lambda dialog: dialog.accept())
    rows.nth(2).get_by_text("移除").click()
    expect(rows).to_have_count(6)
    rows.first.locator("summary").click()
    page.get_by_label("第 1 格台词").fill("我们仨，正好！")
    click("保存这一格")
    expect(page.get_by_text("这格分镜已保存", exact=False)).to_be_visible()
    click("确认分镜")
    click("绘制缺图")
    expect(page.locator(".studio-steps")).to_contain_text("6 / 6 格就绪", timeout=45000)
    click("去合成导出")
    expect(page.locator(".position-preview img")).to_have_count(6)
    expect(page.get_by_role("button", name="手机 3:4")).to_have_count(0)
    page.screenshot(path=out / "03-export.png", full_page=True)
    click("合成长图")
    expect(page.locator(".compose-preview img")).to_be_visible(timeout=45000)
    with page.expect_download() as download:
        click("下载 PNG")
    dest = out / "04-offline-strip.png"
    download.value.save_as(dest)
    with Image.open(dest) as im:
        assert im.format == "PNG" and im.size == (888, 5208)
        assert all(
            len(im.crop((24, i * 864 + 24, 864, i * 864 + 864)).getcolors(1000000)) > 50
            for i in range(6)
        )
    with page.expect_download(timeout=45000) as slide_download:
        click("导出多图 ZIP")
    zip_dest = out / "05-offline-slides.zip"
    slide_download.value.save_as(zip_dest)
    with ZipFile(zip_dest) as archive:
        assert archive.namelist() == [f"{i:02}.png" for i in range(1, 7)]
        for filename in archive.namelist():
            with archive.open(filename) as file, Image.open(file) as slide:
                assert slide.format == "PNG" and slide.size == (1080, 1080)
    page.reload()
    expect(page.locator(".compose-preview img")).to_be_visible()
    assert not errors, errors
    assert not calls, calls
    browser.close()
    print(
        "PASS • source → edit 6→7→6, move/remove, dialogue, six mock images, 888×5208 PNG, six ordered 1080×1080 slides, resume"
    )

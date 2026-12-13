"""Browser smoke for the web mailbox and its temporary updater status directory."""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

status = Path(os.environ["UPDATE_STATUS_PATH"])
inbox = Path(os.environ["UPDATE_INBOX"])

with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.environ["CHROMIUM_EXECUTABLE_PATH"], args=["--no-sandbox"]
    )
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.goto(os.environ["COMIC_TEST_URL"])
    page.get_by_role("tab", name="注册").click()
    page.get_by_label("邮箱").fill("maintainer@example.test")
    password = "not-a-real-password-123"
    page.get_by_label("密码").fill(password)
    page.get_by_role("button", name="注册账号").click()
    expect(page.get_by_text("注册成功", exact=False)).to_be_visible()
    page.get_by_label("密码").fill(password)
    page.get_by_role("button", name="登录，开始创作").click()
    page.get_by_role("button", name="版本 v0.3.0 · 有新版").click()
    dialog = page.get_by_role("dialog", name="工坊更新")
    expect(dialog.get_by_text("可用版本：v0.4.0", exact=False)).to_be_visible()
    dialog.get_by_role("button", name="准备更新").click()
    expect(dialog.get_by_text("请先保存手头的编辑", exact=False)).to_be_visible()
    assert not (inbox / "request.json").exists()
    page.screenshot(path=str(status.parent / "update-confirm.png"))
    dialog.get_by_role("button", name="确认更新到 v0.4.0").click()
    expect(dialog.get_by_text("已提交，等待服务器接收。")).to_be_visible()
    assert json.loads((inbox / "request.json").read_text()) == {"version": "v0.4.0"}
    (inbox / "request.json").unlink()
    status.write_text(json.dumps({"phase": "done", "current": "v0.4.0"}))
    expect(dialog.get_by_role("button", name="重新加载网页")).to_be_visible(
        timeout=9000
    )
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    browser.close()
    print("PASS: release shown, confirmation required, one request, status refreshed")

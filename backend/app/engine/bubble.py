"""从浏览器实际布局读取气泡尺寸，不按字符数估算。"""

from typing import Literal

from playwright.async_api import Page


class DialogueOverflowError(ValueError):
    """台词在指定气泡内无法完整显示。"""


async def check_bubbles(page: Page, overflow: Literal["error", "truncate"] = "error") -> None:
    """逐个比较滚动尺寸与可见尺寸，截断模式同步显示提示标记。"""
    if overflow not in ("error", "truncate"):
        raise ValueError("气泡溢出策略必须为 error 或 truncate")
    bubbles = page.locator(".dialogue")
    for index in range(await bubbles.count()):
        bubble = bubbles.nth(index)
        dimensions = await bubble.evaluate(
            """element => ({
                scrollHeight: element.scrollHeight,
                clientHeight: element.clientHeight,
                scrollWidth: element.scrollWidth,
                clientWidth: element.clientWidth
            })"""
        )
        if (
            dimensions["scrollHeight"] > dimensions["clientHeight"]
            or dimensions["scrollWidth"] > dimensions["clientWidth"]
        ):
            if overflow == "error":
                number = await bubble.evaluate(
                    "e => [...document.querySelectorAll('.panel')].indexOf(e.closest('.panel'))+1"
                )
                raise DialogueOverflowError(f"第 {number} 格气泡台词超出容量")
            await bubble.evaluate(
                """element => {
                    element.style.overflow = 'hidden';
                    element.closest('.panel').querySelector('.truncated').hidden = false;
                }"""
            )

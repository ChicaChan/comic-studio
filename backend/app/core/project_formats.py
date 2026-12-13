"""首个已发布的作品格式。新增格式时保留已有作品的语义。"""

from dataclasses import dataclass
from typing import Literal

ProjectFormatId = Literal["four_panel", "event_story"]
MAX_SHOTS = 16
DEFAULT_PROJECT_FORMAT: ProjectFormatId = "four_panel"


@dataclass(frozen=True, slots=True)
class ProjectFormat:
    panel_count: int
    layout: str


PROJECT_FORMATS = {DEFAULT_PROJECT_FORMAT: ProjectFormat(panel_count=4, layout="2x2")}


Layout = Literal["mobile", "2x2", "focus", "strip"]
Bubble = Literal["tl", "tr", "bl", "br"]
CANVAS: dict[Layout, tuple[int, int]] = {
    "mobile": (1080, 1440),
    "2x2": (1600, 1200),
    "focus": (1600, 1500),
    "strip": (888, 3444),
}


def suggested_bubble(index: int, shot: str) -> Bubble:
    if "靠左" in shot:
        return "tr"
    if "靠右" in shot:
        return "tl"
    return "tl" if index % 2 == 0 else "tr"


def canvas_size(layout: Layout, count: int) -> tuple[int, int]:
    if layout == "strip" and count != 4 and 2 <= count <= MAX_SHOTS:
        # 840px square art, 24px gutters and margins. Preserve the legacy canvas for four.
        return 888, count * 864 + 24
    if count != 4:
        raise ValueError("非四格作品请选择纵向条漫")
    return CANVAS[layout]

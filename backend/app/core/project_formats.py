"""首个已发布的作品格式。新增格式时保留已有作品的语义。"""

from dataclasses import dataclass
from typing import Literal

ProjectFormatId = Literal["four_panel"]
DEFAULT_PROJECT_FORMAT: ProjectFormatId = "four_panel"


@dataclass(frozen=True, slots=True)
class ProjectFormat:
    panel_count: int
    layout: str


PROJECT_FORMATS = {DEFAULT_PROJECT_FORMAT: ProjectFormat(panel_count=4, layout="2x2")}

"""显式导入全部声明式模型，让 Alembic 获取完整 metadata。"""

from app.models.asset import Asset
from app.models.character import Character
from app.models.generation_job import GenerationJob
from app.models.page import Page
from app.models.page_render import PageRender
from app.models.panel import Panel
from app.models.panel_version import PanelVersion
from app.models.project import Project
from app.models.user import User

__all__ = [
    "Asset",
    "Character",
    "GenerationJob",
    "Page",
    "PageRender",
    "Panel",
    "PanelVersion",
    "Project",
    "User",
]

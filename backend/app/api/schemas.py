"""接口输入与模型输出各自严格校验，不以默认值修补模型缺项。"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
    model_validator,
)

from app.core.project_formats import (
    DEFAULT_PROJECT_FORMAT,
    PROJECT_FORMATS,
    Bubble,
    Layout,
    ProjectFormatId,
    suggested_bubble,
)

PANEL_COUNT = PROJECT_FORMATS[DEFAULT_PROJECT_FORMAT].panel_count

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Title = Annotated[NonEmpty, Field(max_length=255)]
Idea = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Credentials(StrictModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=320)]
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        """仅校验本地邮箱结构，不查询 DNS 或调用外部服务。"""
        local, separator, domain = value.rpartition("@")
        if not separator or not local or "@" in local or "." not in domain:
            raise ValueError("邮箱格式不合法")
        if any(character.isspace() for character in value) or not all(domain.split(".")):
            raise ValueError("邮箱格式不合法")
        return value.casefold()


class Registration(Credentials):
    password: Annotated[str, Field(min_length=8)]

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码最多 72 个 UTF-8 字节")
        return value


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str


class TokenRead(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class ProjectCreate(StrictModel):
    title: Title
    idea: Idea = ""
    format: ProjectFormatId = DEFAULT_PROJECT_FORMAT
    genre: Annotated[NonEmpty, Field(max_length=100)]
    style: Title
    language: Annotated[NonEmpty, Field(max_length=32)] = "zh-CN"


class ProjectPatch(StrictModel):
    title: Title | None = None
    idea: Idea | None = None
    genre: Annotated[NonEmpty, Field(max_length=100)] | None = None
    style: Title | None = None
    language: Annotated[NonEmpty, Field(max_length=32)] | None = None

    @field_validator("title", "idea", "genre", "style", "language")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("项目字段不能为 null")
        return value


class ProjectRead(ProjectCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    owner_id: int


class CharacterCreate(StrictModel):
    name: Annotated[NonEmpty, Field(max_length=100)]
    appearance_anchor: NonEmpty


class CharacterPatch(StrictModel):
    name: Annotated[NonEmpty, Field(max_length=100)] | None = None
    appearance_anchor: NonEmpty | None = None

    @field_validator("name", "appearance_anchor")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("角色字段不能为 null")
        return value


class Review(StrictModel):
    asset_id: int
    approved: bool


class CharacterRead(CharacterCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    approved: bool
    reference_asset_id: int | None


class AssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    storage_path: str
    mime: str
    width: int
    height: int
    sha256: str
    bytes: int


class Composition(StrictModel):
    layout: Layout = "2x2"
    bubbles: Annotated[
        list[Bubble | Literal["auto"]], Field(min_length=PANEL_COUNT, max_length=PANEL_COUNT)
    ] = Field(default_factory=lambda: ["auto"] * PANEL_COUNT)


class SavedRenderRead(Composition):
    asset_id: int
    overflow: Literal["error", "truncate"]
    vertical: bool


class InspirationCandidate(StrictModel):
    title: Title
    logline: NonEmpty
    style_prompt: Title
    beats: Annotated[list[NonEmpty], Field(min_length=PANEL_COUNT, max_length=PANEL_COUNT)]


class InspirationResult(StrictModel):
    candidates: Annotated[list[InspirationCandidate], Field(min_length=3, max_length=3)]


class PanelContent(StrictModel):
    reply: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    scene: NonEmpty
    action: NonEmpty
    expression: NonEmpty
    shot: Annotated[NonEmpty, Field(max_length=100)]
    dialogue: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]


class StoryboardResult(StrictModel):
    panels: Annotated[list[PanelContent], Field(min_length=PANEL_COUNT, max_length=PANEL_COUNT)]


class PanelRead(BaseModel):
    """新建项目的空格也可读取，生成结果另用非空模型校验。"""

    model_config = ConfigDict(from_attributes=True)
    id: int
    index: int
    scene: str
    action: str
    expression: str
    shot: str
    dialogue: str
    reply: str
    current_version_id: int | None

    @computed_field
    @property
    def suggestion(self) -> Bubble:
        return suggested_bubble(self.index, self.shot)


class StoryboardRead(BaseModel):
    panels: Annotated[list[PanelRead], Field(min_length=PANEL_COUNT, max_length=PANEL_COUNT)]


class PanelPatch(StrictModel):
    """允许单格修改；仅修改台词时保留底图。"""

    scene: Annotated[NonEmpty, Field(max_length=2000)] | None = None
    action: Annotated[NonEmpty, Field(max_length=2000)] | None = None
    expression: Annotated[NonEmpty, Field(max_length=2000)] | None = None
    shot: Annotated[NonEmpty, Field(max_length=100)] | None = None
    reply: Annotated[str, Field(max_length=60)] | None = None
    dialogue: Annotated[str, Field(max_length=2000)] | None = None

    @model_validator(mode="after")
    def require_values(self):
        if not self.model_fields_set or any(
            getattr(self, key) is None for key in self.model_fields_set
        ):
            raise ValueError("至少提供一个字段，且不能为 null")
        return self


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    panel_id: int
    kind: str
    status: str
    attempts: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class PanelVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    panel_id: int
    asset_id: int | None
    model: str
    prompt: str
    status: str
    error: str | None


class JobCreated(BaseModel):
    job_id: int
    status: str


class UsageRead(BaseModel):
    calls: int
    failures: int
    cost: str


class PitchRequest(StrictModel):
    material: Idea = ""
    tone: Literal["日常", "脑洞"] = "脑洞"
    batch: Annotated[int, Field(ge=0)] = 0
    avoid: Annotated[list[Title], Field(max_length=6)] = Field(default_factory=list)


class Pitch(StoryboardResult):
    title: Annotated[NonEmpty, Field(max_length=32)]
    mechanism: Annotated[NonEmpty, Field(max_length=24)]
    opening: Annotated[NonEmpty, Field(max_length=64)]
    conflict: Annotated[NonEmpty, Field(max_length=64)]
    payoff: Annotated[NonEmpty, Field(max_length=64)]
    character: CharacterCreate
    style: Title


class PitchResult(StrictModel):
    pitches: Annotated[list[Pitch], Field(min_length=3, max_length=3)]

    @model_validator(mode="after")
    def distinct(self):
        for attr in ("title", "mechanism", "payoff"):
            if len({getattr(p, attr) for p in self.pitches}) != 3:
                raise ValueError("三张选题须有不同的标题、喜剧逻辑和包袱")
        return self


class StartProject(ProjectCreate):
    pitch: Pitch | None = None

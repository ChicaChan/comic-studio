"""后端独占的环境配置，不向浏览器暴露模型密钥。"""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DAILY_QUOTA = 20


class Settings(BaseSettings):
    """根目录 .env 为默认配置来源，进程环境变量优先。"""

    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    database_url: str = f"sqlite+aiosqlite:///{REPOSITORY_ROOT / 'data/comic-studio.db'}"
    image_base_url: str = ""
    image_api_key: SecretStr = Field(default=SecretStr(""), repr=False)
    image_reference_mode: Literal["off", "edit"] = "off"
    image_model: str = ""
    image_provider: Literal["mock", "openai_compat"] = "mock"
    text_base_url: str = ""
    text_api_key: SecretStr = Field(default=SecretStr(""), repr=False)
    text_model: str = ""
    text_provider: Literal["mock", "openai_compat"] = "mock"
    asset_directory: Path = REPOSITORY_ROOT / "data/assets"
    secret_key: SecretStr = Field(default=SecretStr(""), repr=False)
    access_token_expire_minutes: int = Field(default=30, ge=1)
    max_concurrent_jobs: int = Field(default=4, ge=1)
    default_daily_quota: int = Field(default=DEFAULT_DAILY_QUOTA, ge=0)
    chromium_executable_path: str | None = None
    render_prewarm_browser: bool = False

    @field_validator("database_url")
    @classmethod
    def require_async_sqlite(cls, value: str) -> str:
        """Phase 0 只接受 SQLite 异步驱动，避免部署配置偏离。"""
        if make_url(value).drivername != "sqlite+aiosqlite":
            raise ValueError("Phase 0 仅支持 sqlite+aiosqlite")
        return value


settings = Settings()

"""Application settings, read from the environment and `.env`."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Process-wide settings. Every variable is documented in `.env.example`."""

    # `.env` is looked up next to the backend and at the repository root, so
    # `uv run ...` works from `backend/`. In Docker the variables come from compose.
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "postgresql+psycopg://aipm:aipm@localhost:5432/aipm"
    timezone: str = "Australia/Sydney"


@lru_cache
def get_settings() -> Settings:
    return Settings()

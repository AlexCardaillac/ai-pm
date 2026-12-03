"""Application settings, read from the environment and `.env`."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SESSION_SECRET = "dev-only-insecure-session-secret-change-me"


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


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
    database_url: str = "postgresql+psycopg://aipm:aipm@127.0.0.1:5432/aipm"
    timezone: str = "Australia/Sydney"

    # Comma-separated feature packages under app/features, loaded in this order.
    features: str = "tasks"

    # Auth: argon2 hash from `just hash-password`; secret that signs the session cookie.
    app_password_hash: SecretStr | None = None
    session_secret: SecretStr = SecretStr(DEV_SESSION_SECRET)
    # Origins allowed to send state-changing requests (CSRF defence), comma-separated.
    app_origins: str = "http://localhost:5173,http://localhost:4173,http://localhost:8000"

    @property
    def feature_names(self) -> list[str]:
        return _csv(self.features)

    @property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset(origin.rstrip("/") for origin in _csv(self.app_origins))

    @property
    def secure_cookies(self) -> bool:
        # Secure cookies need HTTPS; dev and tests run over plain http.
        return self.app_env == "prod"

    @field_validator("app_password_hash", mode="before")
    @classmethod
    def _blank_hash_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("session_secret", mode="before")
    @classmethod
    def _blank_secret_is_unset(cls, value: object) -> object:
        return DEV_SESSION_SECRET if value in ("", None) else value

    @model_validator(mode="after")
    def _check_prod_secrets(self) -> Self:
        if self.app_env == "prod" and self.session_secret.get_secret_value() == DEV_SESSION_SECRET:
            raise ValueError("SESSION_SECRET must be set in production (just gen-secret)")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

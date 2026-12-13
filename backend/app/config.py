"""Application settings, read from the environment and `.env`."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SESSION_SECRET = "dev-only-insecure-session-secret-change-me"
DEV_MCP_TOKEN = "dev-only-insecure-mcp-token-change-me"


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
    features: str = "tasks,chat,push,google,briefing"

    # Auth: argon2 hash from `just hash-password`; secret that signs the session cookie.
    app_password_hash: SecretStr | None = None
    session_secret: SecretStr = SecretStr(DEV_SESSION_SECRET)
    # Origins allowed to send state-changing requests (CSRF defence), comma-separated.
    app_origins: str = "http://localhost:5173,http://localhost:4173,http://localhost:8000"
    # Proxies whose X-Forwarded-For / -Proto headers are believed (IPs or CIDR networks,
    # comma-separated). Empty: the connecting address is the client. Production: Caddy.
    trusted_proxies: str = ""

    # Agent (M3). The owner's name goes into the system prompt.
    owner_name: str = "the owner"
    gemini_api_key: SecretStr | None = None
    llm_routine_model: str = "gemini-3.5-flash-lite"
    llm_planning_model: str = "gemini-3.8-flash"
    # Optional fallback for when the routine model is rate limited: "<provider>:<model>",
    # any provider `init_chat_model` knows (its package and API key must be installed).
    llm_fallback: str | None = None
    # Planning-model requests allowed per day (owner's timezone) before routing falls back.
    planning_daily_quota: int = 18
    # Uses a scripted fake model instead of Gemini (e2e tests). Refused when APP_ENV=prod.
    agent_fake_model: bool = False
    # Bearer token for the MCP servers at /mcp/<feature>/. Generate with `just gen-mcp-token`.
    mcp_token: SecretStr = SecretStr(DEV_MCP_TOKEN)
    # Where the agent reaches the MCP servers (this same process).
    mcp_base_url: str = "http://127.0.0.1:8000/mcp"

    # Web Push (M4). Generate the pair once with `just gen-vapid`. The subject is a
    # "mailto:you@example.com" address push services can contact about problems.
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    vapid_subject: str | None = None

    # Google Calendar (M5): a "Web application" OAuth client from Google Cloud Console. The
    # redirect URI is <the app's origin>/api/google/callback, one per origin you use.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # Fernet key that encrypts the stored Google token. Generate with `just gen-token-key`.
    token_encryption_key: SecretStr | None = None

    @property
    def feature_names(self) -> list[str]:
        return _csv(self.features)

    @property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset(origin.rstrip("/") for origin in _csv(self.app_origins))

    @property
    def trusted_proxy_list(self) -> list[str]:
        return _csv(self.trusted_proxies)

    @property
    def json_logs(self) -> bool:
        # One JSON object per line in production (docker compose logs); plain text elsewhere.
        return self.app_env == "prod"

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

    @field_validator("mcp_token", mode="before")
    @classmethod
    def _blank_mcp_token_is_unset(cls, value: object) -> object:
        return DEV_MCP_TOKEN if value in ("", None) else value

    @field_validator(
        "gemini_api_key",
        "llm_fallback",
        "vapid_public_key",
        "vapid_private_key",
        "vapid_subject",
        "google_client_id",
        "google_client_secret",
        "token_encryption_key",
        mode="before",
    )
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if value == "" else value

    def missing_in_production(self) -> list[str]:
        """The variables production needs that are unset or still at their dev default.
        A feature's secrets are needed only when the feature is enabled."""
        features = set(self.feature_names)
        required: dict[str, bool] = {
            "SESSION_SECRET": self.session_secret.get_secret_value() != DEV_SESSION_SECRET,
            "MCP_TOKEN": self.mcp_token.get_secret_value() != DEV_MCP_TOKEN,
            "APP_PASSWORD_HASH": self.app_password_hash is not None,
        }
        if "chat" in features:
            required["GEMINI_API_KEY"] = self.gemini_api_key is not None
        if "push" in features:
            required["VAPID_PUBLIC_KEY"] = self.vapid_public_key is not None
            required["VAPID_PRIVATE_KEY"] = self.vapid_private_key is not None
            required["VAPID_SUBJECT"] = self.vapid_subject is not None
        if "google" in features:
            required["GOOGLE_CLIENT_ID"] = self.google_client_id is not None
            required["GOOGLE_CLIENT_SECRET"] = self.google_client_secret is not None
            required["TOKEN_ENCRYPTION_KEY"] = self.token_encryption_key is not None
        return [name for name, present in required.items() if not present]

    @model_validator(mode="after")
    def _check_prod_secrets(self) -> Self:
        if self.app_env == "prod":
            if missing := self.missing_in_production():
                raise ValueError(
                    "Production needs these variables in .env (see .env.example): "
                    + ", ".join(missing)
                )
            if self.agent_fake_model:
                raise ValueError("AGENT_FAKE_MODEL is for tests only and can't run in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

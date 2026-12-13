import pytest
from pydantic import ValidationError

from app.config import DEV_MCP_TOKEN, Settings


def make(**values: object) -> Settings:
    """Settings from these values only: the owner's .env must not leak into the tests."""
    return Settings(_env_file=None, **values)  # pyright: ignore[reportCallIssue]


PROD: dict[str, object] = {
    "app_env": "prod",
    "session_secret": "s" * 40,
    "mcp_token": "m" * 40,
    "app_password_hash": "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA",
    "gemini_api_key": "g" * 20,
    "vapid_public_key": "public",
    "vapid_private_key": "private",
    "vapid_subject": "mailto:owner@example.com",
    "google_client_id": "id.apps.googleusercontent.com",
    "google_client_secret": "secret",
    "token_encryption_key": "k" * 44,
    "features": "tasks,chat,push,google,briefing",
}


def test_production_settings_load_when_secrets_are_set() -> None:
    settings = make(**PROD)
    assert settings.mcp_token.get_secret_value() == "m" * 40
    assert settings.json_logs


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"mcp_token": ""}, "MCP_TOKEN"),
        ({"session_secret": ""}, "SESSION_SECRET"),
        ({"app_password_hash": ""}, "APP_PASSWORD_HASH"),
        ({"gemini_api_key": ""}, "GEMINI_API_KEY"),
        ({"vapid_private_key": ""}, "VAPID_PRIVATE_KEY"),
        ({"vapid_subject": ""}, "VAPID_SUBJECT"),
        ({"google_client_secret": ""}, "GOOGLE_CLIENT_SECRET"),
        ({"token_encryption_key": ""}, "TOKEN_ENCRYPTION_KEY"),
        ({"agent_fake_model": True}, "AGENT_FAKE_MODEL"),
    ],
)
def test_production_refuses_missing_secrets_and_dev_defaults(
    override: dict[str, object], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        make(**{**PROD, **override})


def test_production_lists_every_missing_variable_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("SESSION_SECRET", "MCP_TOKEN", "APP_PASSWORD_HASH"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValidationError, match=r"SESSION_SECRET, MCP_TOKEN, APP_PASSWORD_HASH \["):
        make(app_env="prod", features="tasks")


def test_a_disabled_feature_needs_no_secrets() -> None:
    blank = {"vapid_public_key": "", "google_client_id": "", "token_encryption_key": ""}
    settings = make(**{**PROD, **blank, "features": "tasks,chat"})

    assert settings.missing_in_production() == []


def test_dev_settings_need_no_secrets() -> None:
    settings = make(app_env="dev", features="tasks,chat,push,google")
    assert not settings.json_logs
    assert "SESSION_SECRET" in settings.missing_in_production()


def test_trusted_proxies_are_a_comma_separated_list() -> None:
    settings = make(trusted_proxies=" 10.0.0.0/8, 172.16.0.0/12 ,")
    assert settings.trusted_proxy_list == ["10.0.0.0/8", "172.16.0.0/12"]
    assert make(trusted_proxies="").trusted_proxy_list == []


def test_blank_values_mean_unset() -> None:
    settings = make(mcp_token="", gemini_api_key="", llm_fallback="")
    assert settings.mcp_token.get_secret_value() == DEV_MCP_TOKEN
    assert settings.gemini_api_key is None
    assert settings.llm_fallback is None
